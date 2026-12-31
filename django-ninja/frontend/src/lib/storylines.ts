export type StorylineMeeting = {
  date: string | null;
  committee: string;
};

export type StorylineCard = {
  id: number;
  slug: string;
  title: string;
  question: string;
  status: string;
  last_anchor_date: string | null;
  repeat: boolean;
  meetings?: StorylineMeeting[];
};

export const HOME_STORYLINE_COUNT = 10;
export const STORYLINES_PER_SLIDE = 5;

export function storylineHref(slug: string): string {
  return `/storylines/${slug}/`;
}

export function chunkStorylines(
  storylines: StorylineCard[],
  size = STORYLINES_PER_SLIDE,
): StorylineCard[][] {
  const slides: StorylineCard[][] = [];
  for (let index = 0; index < storylines.length; index += size) {
    slides.push(storylines.slice(index, index + size));
  }
  return slides;
}
