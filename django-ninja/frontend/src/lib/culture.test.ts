import { describe, it, expect } from "vitest";
import {
  categoryLabel,
  connectionLabel,
  culturePeopleHref,
  culturePersonHref,
} from "./culture";

describe("culturePeopleHref", () => {
  it("points at the Culture listing page", () => {
    expect(culturePeopleHref()).toBe("/culture/");
  });
});

describe("culturePersonHref", () => {
  it("builds a profile path under /culture/people/", () => {
    expect(culturePersonHref("lizzie-borden")).toBe(
      "/culture/people/lizzie-borden/",
    );
  });
});

describe("categoryLabel", () => {
  it("labels famous and influencer categories", () => {
    expect(categoryLabel("famous")).toBe("Famous");
    expect(categoryLabel("influencer")).toBe("Influencer");
  });
});

describe("connectionLabel", () => {
  it("labels Fall River connections", () => {
    expect(connectionLabel("born_and_raised")).toBe(
      "Born and raised in Fall River",
    );
    expect(connectionLabel("other")).toBe("Fall River connection");
  });
});
