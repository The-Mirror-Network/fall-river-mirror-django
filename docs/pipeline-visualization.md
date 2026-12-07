# Pipeline visualization

This document visualizes the Fall River Mirror content pipeline end-to-end, with a deep dive into how the **extraction pass** pulls in data and where its output lives.

The main pipeline runs as **three sequential sections** against a shared SQLite store:

1. **Ingestion** — discover videos and pull transcripts into the `transcripts` table.
2. **Extraction** — turn each transcript into structured "anchor" rows via GemmaNye (4-pass Gemini).
3. **Content creation** — journalists, bullet points, and art, fed by extraction output.

Extraction sits **between** ingestion and content creation: it consumes the raw transcript and produces the structured grounding that downstream content agents are designed to read from. The wiring that auto-chains these three sections inside `POST /pipeline/run` is not complete in code yet — today extraction is invoked manually via `POST /extract/anchors/{youtube_id}` — see [§5 Open seams](#5-open-seams).

---

## 1. End-to-end map (main pipeline)

```mermaid
flowchart LR
  subgraph ingest [1 · Ingestion]
    direction TB
    YT[YouTube channel]:::ext
    YT --> QM[VideoQueueManager<br/>queue_new_videos]
    QM --> CAP{captions on YouTube?<br/>_check_captions via<br/>youtube-transcript-api}
    CAP -->|yes| F1[transcript_available = 1]
    CAP -->|no| F0[transcript_available = 0<br/>Whisper required at fetch]
    F1 --> VQ[(video_queue)]
    F0 --> VQ
    VQ --> TM[TranscriptManager<br/>reads transcript_available flag<br/>→ youtube-transcript-api OR Whisper]
    TM --> TR[(transcripts)]
  end

  subgraph extract [2 · Extraction · GemmaNye 4-pass Gemini]
    direction TB
    P0[[Transcript reuse<br/>Gemini 3.x: CachedContent TTL 900s<br/>Gemini 4 Neon: inline each pass · implicit cache]]:::cache
    P1[Pass 1 · extract<br/>schema: ExtractEnvelope<br/>→ draft factual_anchor_items]
    P2[Pass 2 · fact_check<br/>input: draft_anchors_json<br/>schema: FactCheckEnvelope<br/>→ verified anchors + fact_check_audit]
    P3[Pass 3 · bullets + committee<br/>input: committee_list<br/>schema: BulletsAndCommittee<br/>→ executive_summary + primary_committee]
    P4[Pass 4 · spell_check<br/>input: pass-2 anchors + pass-3 bullets<br/>schema: SpellCheckEnvelope<br/>→ spelling-clean anchors + bullets<br/>+ spelling_corrections]
    AN[(anchors)]
    FCR[(fact_check_removals)]
    SC[(spelling_corrections)]
    P1 -->|draft anchors| P2
    P2 -->|verified anchors| P4
    P3 -->|bullets| P4
    P2 --> FCR
    P4 ==>|doc_type=factual_anchor| AN
    P4 ==>|doc_type=executive_summary| AN
    P4 --> SC
    AN -.->|embedded_at NULL<br/>no consumer yet| VS[(future vector store)]:::future
  end

  subgraph create [3 · Content creation]
    J[Journalist agent<br/>xAI Grok]
    J --> AR[(articles)]
    AR --> BP[AureliusStone<br/>bullet-points pass]
    BP --> AR
    AR --> IMG[FRA1 / SpectraVeritas<br/>image agent]
    IMG --> ART[(art)]
  end

  TR ==>|gemini cache| P0
  AN -. intended feed,<br/>not yet wired .-> J

  classDef ext fill:#0b3954,color:#fff,stroke:#0b3954
  classDef future fill:#f2f2f2,color:#666,stroke-dasharray: 4 4
  classDef cache fill:#fff4d6,color:#7a5a00,stroke:#7a5a00
```

**Hard stop**: if transcript fetch returns no targets, `/pipeline/run` short-circuits before any article or image work (`api/routes/pipeline.py`).

---

## 2. Main pipeline — sequencing and gates

```mermaid
flowchart TD
  A[POST /pipeline/run] --> B{queue_mode}
  B -->|Use Whisper| C[run_build_queue<br/>YouTube Data API → video_queue]
  B -->|Skip Whisper| D[skip queue build]
  C --> E[run_bulk_fetch_transcripts<br/>video_queue ⊖ transcripts]
  D --> E
  E -->|0 fetched| STOP[/return success=false/]:::stop
  E -->|≥1 fetched| X[run_extract_anchors<br/>per new transcript<br/>GemmaNye 4-pass Gemini<br/>writes anchors + fact_check_removals]:::planned
  X --> F[run_bulk_write_articles<br/>transcripts ⊖ articles<br/>planned: read anchors as context]:::partplanned
  F --> G[run_bullet_points_batch<br/>articles WHERE bullet_points empty]
  G --> H[run_image_batch<br/>articles WITH bullets, no art row]

  classDef stop fill:#fde2e2,color:#a31919,stroke:#a31919
  classDef planned fill:#eef4ff,color:#0b3954,stroke:#0b3954,stroke-dasharray: 5 4
  classDef partplanned fill:#fffbe6,color:#7a5a00,stroke:#7a5a00,stroke-dasharray: 5 4
```

**Legend.** Solid boxes = wired in `/pipeline/run` today. Dashed blue box = step in the intended sequence that exists as a route (`POST /extract/anchors/{youtube_id}`) but is not yet auto-invoked by `/pipeline/run`. Dashed yellow box = step that runs today but is **partially** complete — it executes, but does not yet consume the upstream `anchors` rows it's meant to be grounded in.

**No central status column.** Each stage's eligibility is a SQL anti-join on the next table. Progress is implicit in which tables hold which rows for a given `youtube_id`.

| Stage | "Ready when…" | Code |
| --- | --- | --- |
| Queue | YouTube ID not in `transcripts` | `app/services/pipeline_service.py` ~L268 |
| Transcript | row in `video_queue`, not in `transcripts` | `~L307` |
| **Extraction** *(planned auto-invoke)* | `transcripts.content` non-empty for `youtube_id`; no `anchors` row for this run | `~L949` |
| Article | `transcripts` LEFT JOIN `articles` WHERE `a.id IS NULL` | `~L550` |
| Bullets | `articles.bullet_points` empty/null | `~L698` |
| Art | bullets non-empty, no `art.article_id` | `~L780` |

---

## 3. Extraction pass — how it pulls in data

The extraction pass is `PipelineService.run_extract_anchors()` (`app/services/pipeline_service.py` ~L864) dispatching to `GemmaNye.extract()` (`app/agent_kit/agents/extractors/gemma_nye.py`).

### 3a. Data sources consumed

```mermaid
flowchart LR
  subgraph inputs [Inputs read at extract time]
    direction TB
    REQ[Path param<br/>youtube_id]
    TRC[(transcripts)<br/>content, yt_published_date]
    ENUM[Committee enum<br/>app/data/enum_classes.py]
    SI[System instructions .md<br/>extract / fact_check / bullets]
    UP[User prompts .md<br/>extract / fact_check / bullets]
    BIO[Bio + description .md<br/>identity context]
  end

  subgraph agent [GemmaNye agent]
    LOAD[load_transcript_for_youtube_id<br/>pipeline_service ~L949]
    META[meeting_date =<br/>yt_published_date 0..10]
    PROMPT[render user prompts<br/>youtube_video_id, meeting_date,<br/>draft_anchors_json, committee_list]
    CACHE[Transcript reuse<br/>3.x CachedContent / 4 Neon inline]
  end

  REQ --> LOAD --> META
  TRC --> LOAD
  LOAD --> CACHE
  SI --> CACHE
  UP --> PROMPT
  BIO --> CACHE
  ENUM --> PROMPT
  PROMPT --> CACHE
```

**Not consumed:** crawled pages, prior `anchors` rows, article bodies, external URLs at runtime. The agent works only from the SQLite transcript plus the prompt scaffolding bundled in the repo.

### 3b. Four-pass Gemini choreography

```mermaid
sequenceDiagram
  participant R as Router
  participant PS as PipelineService
  participant G as GemmaNye
  participant CC as Gemini CachedContent
  participant API as Gemini API
  participant AM as AnchorManager

  R->>PS: run_extract_anchors(youtube_id)
  PS->>PS: SELECT content, yt_published_date FROM transcripts
  PS->>G: extract(youtube_video_id, transcript, meeting_date)

  rect rgba(180,210,240,0.4)
    Note over G,CC: Pass 0 — transcript reuse<br/>(Gemini 3.x: caches.create; Gemini 4 Neon: skip / inline)
    G->>CC: create_cache(transcript) or inline path
  end

  rect rgba(200,230,200,0.4)
    Note over G,API: Pass 1 — extract<br/>schema = ExtractEnvelope
    G->>API: generate(user_prompt, cached_content or inline transcript)
    API-->>G: factual_anchor_items (draft)
  end

  rect rgba(240,220,180,0.4)
    Note over G,API: Pass 2 — fact_check<br/>schema = FactCheckEnvelope
    G->>API: generate(user_prompt + draft_anchors_json)
    API-->>G: fact_checked items + fact_check_audit
  end

  rect rgba(220,200,240,0.4)
    Note over G,API: Pass 3 — bullets + committee<br/>schema = BulletsAndCommittee
    G->>API: generate(user_prompt + committee_list)
    API-->>G: executive_summary_bullets + primary_committee
  end

  rect rgba(255,210,210,0.4)
    Note over G,API: Pass 4 — spell_check<br/>schema = SpellCheckEnvelope
    G->>API: generate(user_prompt + pass-2 anchors + pass-3 bullets)
    API-->>G: spelling-clean anchors + bullets + spelling_corrections
  end

  G->>G: stitch timestamp_seconds + text_to_embed (on pass-4 anchors)
  G-->>PS: envelope{ run_id, success, data }
  PS->>AM: insert_from_envelope(envelope)
  AM->>AM: INSERT INTO anchors (factual_anchor rows)
  AM->>AM: INSERT INTO anchors (executive_summary rows)
  AM->>AM: INSERT INTO fact_check_removals
  AM->>AM: INSERT INTO spelling_corrections
  AM-->>R: counts + run_id
```

Each pass writes a debug JSON into the video's folder: `logs/{youtube_id}/{ts}_extract_{pass_label}_r{run_id}.json` (`app/agent_kit/agents/extractors/base_extractor.py`, via `app/agent_kit/utility_classes/run_logging.py`). Timing and token usage land in `logs/{youtube_id}/metrics.json`, which covers the **whole** pipeline as a labeled `stages` map — `transcript_fetch`, `extraction`, `article_writing`, `bullet_points`, `image_generation` — in pipeline order. Each stage carries a human `duration` (`MM:SS`, auto `HH:MM:SS` past an hour) plus numeric `elapsed_seconds`, and LLM stages also carry a token breakdown (`prompt` / `cached` / `output` / `total`). The `extraction` stage's `elapsed_seconds` is the full four-pass wall time (including Gemini cache create/delete), while its nested `passes[]` keep each generate call's own time + tokens; the gap is the cache-upload overhead. A top-level `totals` block sums duration and tokens across all stages. Re-extraction gets a fresh `run_id` UUID and **replaces** the `extraction` stage's passes; re-running any single-shot stage replaces that stage entry (per-call debug JSONs stay distinct files). The per-video stage timers live in `app/services/pipeline_service.py` (transcript, extraction, image).

### 3c. Output shape and persistence

```mermaid
flowchart LR
  subgraph env [GemmaNye envelope]
    FAI[factual_anchor_items&lbrack;&rbrack;<br/>timestamp_string, headline, text,<br/>has_official_vote, roll_call_type,<br/>fact_check_note caveat<br/>"empty when confident; appended into text_to_embed when populated",<br/>timestamp_seconds, text_to_embed<br/>"post-pass-4 spelling-clean"]
    ESB[executive_summary_bullets&lbrack;&rbrack;<br/>5–8 strings, post-pass-4 spelling-clean]
    PC[primary_committee<br/>Committee enum value]
    FCA["fact_check_audit&lbrack;&rbrack;<br/>kind (removed|corrected|added|unresolved),<br/>originals (null for added),<br/>corrected_anchor_text (null for removed),<br/>audit_note (REQUIRED issue description)"]
    SCA["spelling_corrections&lbrack;&rbrack;<br/>target_kind (factual_anchor|executive_summary),<br/>corrected_anchor_text (join key for anchor_id),<br/>original_term, corrected_term,<br/>audit_note (empty when confident)"]
  end

  FAI -->|doc_type=factual_anchor| AT[(anchors)]
  ESB -->|doc_type=executive_summary| AT
  PC -.->|currently unused on insert| AT
  FCA --> FCR[(fact_check_removals)]
  SCA --> SC[(spelling_corrections)]
  AM[AnchorManager rejections<br/>rejected_anchor / rejected_audit] --> FCR
  AT -.->|anchor_id FK for kind=corrected/added/unresolved| FCR
  AT -.->|anchor_id FK for every spelling fix| SC
  FCR -.->|kind=unresolved audit_note| EN[AI Editor's note on article]

  AT -. embedded_at NULL .-> VS[future vector store]:::future

  classDef future fill:#f2f2f2,color:#666,stroke-dasharray: 4 4
```

**`fact_check_removals` kinds**: LLM decisions `removed` (fabricated, anchor not saved), `corrected` (details fixed), `added` (milestone the draft missed), and `unresolved` (kept the anchor but the transcript could neither confirm nor refute it). Every LLM row carries a REQUIRED `audit_note` describing the issue; for `unresolved` that note is also appended to the published article as an "AI Editor's note" and mirrored onto the kept anchor's `fact_check_note` for RAG. Two system-synthesized kinds — `rejected_anchor` (empty anchor/bullet text) and `rejected_audit` (malformed audit entry: unknown kind, missing field, orphan join key, or empty `audit_note`) — are written by `AnchorManager` so persistence failures show up in analysis instead of disappearing into logs.

**`anchors` columns written** (`app/data/anchor_manager.py`):
`youtube_id, run_id, doc_type, timestamp_string, timestamp_seconds, anchor_headline, anchor_text, has_official_vote, roll_call_type, fact_check_note, text_to_embed, extractor_name, model, created_at`. Spelling in `anchor_headline` / `anchor_text` is canonical-clean (pass-4 output).

**`spelling_corrections` columns written**:
`youtube_id, run_id, anchor_id (FK to anchors.id — works for both factual_anchor and executive_summary rows), target_kind, original_term, corrected_term, audit_note, extractor_name, model, created_at`. One row per spelling fix applied; multiple rows per anchor are normal when several misspellings co-occurred.

**Placeholder, never populated yet:** `embedded_at`, `embedding_id` — these signal a planned vector-store push that has no producer in `app/` today.

---

## 4. Data sources & sinks at a glance

| Stage | Reads | Writes |
| --- | --- | --- |
| Queue build | YouTube Data API, `transcripts` | `video_queue` |
| Transcript fetch | `video_queue`, YouTube captions / Whisper | `transcripts`; DELETE `video_queue` |
| Article write | `transcripts`, `articles`, `journalists`, `anchors`, `fact_check_removals` (unresolved notes for the "AI Editor's note") | `articles` |
| Bullet points | `articles` | `articles.bullet_points` |
| Image batch | `articles`, `art` | `art` (binary PNG) |
| **Extraction** | `transcripts`, Committee enum, prompt `.md` (incl. canonical Fall River names inlined in the pass-4 spell-check `.md`) | `anchors`, `fact_check_removals`, `spelling_corrections` |
| Editor fact-check | `articles` | read-only report (no writes) |

---

## 5. Open seams

The three-section design above is the target; the code wiring is partially there. These are the gaps that turn the intended sequence into the current reality:

- **Extraction is not yet chained inside `/pipeline/run`.** The intended order is ingestion → extraction → content creation, but today `/pipeline/run` jumps straight from transcript fetch to article writing. Extraction has to be triggered separately via `POST /extract/anchors/{youtube_id}`. Wiring it in between `run_bulk_fetch_transcripts` and `run_bulk_write_articles` is the missing link.
- **Content creation does not yet read from `anchors`.** Journalists currently consume raw `transcripts.content` (`app/services/pipeline_service.py` ~L613). The whole point of extraction is to feed them structured, fact-checked anchors and an executive summary instead — that consumer is the next thing to build.
- **No embedder.** `anchors.embedded_at` / `embedding_id` exist on the schema but nothing writes them. The Typesense index covers published articles, not anchor-level RAG.
- **No status column on `transcripts` / `articles`.** Progress is inferred from anti-joins, so a failed stage shows up as "row not yet present in the next table." Useful to know when debugging stuck items.
- **Ingest FRED-TV Sports as well.** Queue/pipeline scrape is a single `DEFAULT_YOUTUBE_CHANNEL_URL` today (the civic/meeting channel). Also walk [FRED-TV Sports](https://www.youtube.com/@FREDTVSports) (`https://www.youtube.com/@FREDTVSports/videos`) so Durfee/local sports VODs enter `video_queue`. Sports left FREDTV9 around 2020; live coverage is often on Facebook `@FREDTVSports` first.

---

## Files referenced

- Orchestration: `app/services/pipeline_service.py`, `api/routes/pipeline.py`, `api/routes/extractions.py`
- Extraction agent: `app/agent_kit/agents/extractors/gemma_nye.py`, `base_extractor.py`, `schemas.py`
- Extraction context: `app/agent_kit/agents/extractors/context_files/{system_instructions,user_prompts,bios,descriptions}/`
- Persistence: `app/data/anchor_manager.py`, `app/data/create_database.py`, `app/data/transcript_manager.py`
