import fs from "fs";
import path from "path";

const page = fs.readFileSync(path.join(__dirname, "../public/index.html"), "utf8");

// The pages show clients', learners' and mentors' details. A screen recorder was once loaded from here.
test("the page loads no analytics, recorder or other outside script", () => {
  expect(page).not.toMatch(/posthog|gtag|googletagmanager|hotjar|clarity\.ms|fullstory|mixpanel|segment\.com/i);
  const outside = [...page.matchAll(/<script[^>]*\ssrc=["']([^"']+)/gi)].map((m) => m[1]).filter((src) => /^(https?:)?\/\//i.test(src));
  expect(outside).toEqual([]);
});
