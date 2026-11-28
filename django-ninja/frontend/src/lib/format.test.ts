import { describe, it, expect } from "vitest";
import {
  formatNumericDate,
  formatPublishedDate,
  formatMeetingDate,
  formatMeetingDateLong,
} from "./format";

describe("formatNumericDate", () => {
  it("formats current date in America/New_York timezone", () => {
    const date = new Date("2026-11-26T03:30:00.000Z");
    const result = formatNumericDate(date);
    expect(result).toBe("11-25-2026");
  });

  it("formats date at ET midnight boundary", () => {
    const date = new Date("2026-11-26T05:00:00.000Z");
    const result = formatNumericDate(date);
    expect(result).toBe("11-26-2026");
  });

  it("formats meeting date strings without off-by-one", () => {
    const result = formatNumericDate("11-25-2026");
    expect(result).toBe("11-25-2026");
  });
});

describe("formatPublishedDate", () => {
  it("formats ISO timestamp in America/New_York timezone", () => {
    const result = formatPublishedDate("2026-11-26T03:30:00.000Z");
    expect(result).toBe("Wednesday, November 25, 2026");
  });

  it("formats date at ET midnight boundary", () => {
    const result = formatPublishedDate("2026-11-26T05:00:00.000Z");
    expect(result).toBe("Thursday, November 26, 2026");
  });
});

describe("formatMeetingDate", () => {
  it("formats MM-DD-YYYY date strings without off-by-one", () => {
    const result = formatMeetingDate("11-25-2026");
    expect(result).toBe("Nov 25, 2026");
  });

  it("formats ISO date strings without off-by-one", () => {
    const result = formatMeetingDate("2026-11-25");
    expect(result).toBe("Nov 25, 2026");
  });

  it("handles invalid input gracefully", () => {
    const result = formatMeetingDate("invalid");
    expect(result).toBe("invalid");
  });
});

describe("formatMeetingDateLong", () => {
  it("formats MM-DD-YYYY date strings without off-by-one", () => {
    const result = formatMeetingDateLong("11-25-2026");
    expect(result).toBe("Wednesday, November 25, 2026");
  });

  it("formats ISO date strings without off-by-one", () => {
    const result = formatMeetingDateLong("2026-11-25");
    expect(result).toBe("Wednesday, November 25, 2026");
  });
});
