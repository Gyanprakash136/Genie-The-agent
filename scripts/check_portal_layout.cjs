// Run against a local Vite server with Puppeteer on NODE_PATH.
// node scripts/check_portal_layout.cjs http://127.0.0.1:5173 [screenshot-directory]
const assert = require("node:assert/strict");
const path = require("node:path");
const puppeteer = require("puppeteer");

async function check() {
  const browser = await puppeteer.launch({
    executablePath: process.env.CHROME_BIN,
  });
  const base = process.argv[2] || "http://127.0.0.1:5173";
  try {
    for (const [width, height] of [
      [1920, 1080],
      [1440, 900],
      [1280, 800],
      [1024, 768],
      [768, 1024],
      [430, 932],
      [390, 844],
      [375, 812],
      [320, 568],
    ]) {
      const page = await browser.newPage();
      page.setDefaultTimeout(4000);
      await page.setViewport({ width, height });
      await page.goto(base + "/#dev", { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".dp-sidebar");
      await page.evaluate(() => document.fonts.ready);
      const drawer = await page.$eval(
        ".dp-mobile-menu",
        (el) => el.offsetWidth > 0,
      );
      if (drawer) {
        assert.equal(
          await page.$eval(".dp-mobile-menu", (el) =>
            el.getAttribute("aria-expanded"),
          ),
          "false",
        );
        await page.waitForFunction(
          () =>
            getComputedStyle(document.querySelector(".dp-sidebar"))
              .visibility === "hidden",
        );
        await page.click(".dp-mobile-menu");
        await page.waitForSelector(".dp-backdrop");
        assert.ok(
          await page.evaluate(
            () =>
              document.querySelector(".dp-main").inert &&
              document.querySelector("header").inert &&
              getComputedStyle(document.querySelector(".bar nav")).display ===
                "none",
          ),
        );
        await page.keyboard.press("Escape");
        assert.ok(
          await page.$eval(
            ".dp-mobile-menu",
            (el) => el === document.activeElement,
          ),
        );
        await page.waitForFunction(
          () =>
            getComputedStyle(document.querySelector(".dp-sidebar"))
              .visibility === "hidden",
        );
        await page.click(".dp-mobile-menu");
        await page.waitForFunction(
          () =>
            document.querySelector(".dp-sidebar").getBoundingClientRect()
              .left >= 0,
        );
        await page.click(".dp-close");
        await page.waitForFunction(
          () =>
            getComputedStyle(document.querySelector(".dp-sidebar"))
              .visibility === "hidden",
        );
        await page.click(".dp-mobile-menu");
        await page.mouse.click(width - 2, height / 2);
        assert.equal(
          await page.$eval(".dp-mobile-menu", (el) =>
            el.getAttribute("aria-expanded"),
          ),
          "false",
        );
        await page.waitForFunction(
          () =>
            getComputedStyle(document.querySelector(".dp-sidebar"))
              .visibility === "hidden",
        );
        await page.click(".dp-mobile-menu");
        await page.waitForFunction(
          () =>
            document.querySelector(".dp-sidebar").getBoundingClientRect()
              .left >= 0,
        );
        await page.mouse.move(100, height / 2);
        await page.mouse.wheel({ deltaY: 550 });
        await page.waitForFunction(
          () => document.querySelector(".dp-sidebar").scrollTop > 0,
        );
        assert.equal(await page.evaluate(() => scrollY), 0);
        await page.$eval(".dp-sidebar", (el) => (el.scrollTop = 0));
        await page.setViewport({ width: height, height: width });
        if (height > 800)
          await page.waitForFunction(
            () => !document.body.classList.contains("dp-drawer-open"),
          );
        await page.setViewport({ width, height });
        await page.waitForFunction(
          () => document.querySelector(".dp-mobile-menu").offsetWidth > 0,
        );
        if (!(await page.$(".dp-backdrop"))) {
          await page.waitForFunction(
            () =>
              getComputedStyle(document.querySelector(".dp-sidebar"))
                .visibility === "hidden",
          );
          await page.click(".dp-mobile-menu");
        }
      }
      await page.waitForFunction(
        () =>
          document.querySelector(".dp-sidebar").getBoundingClientRect().left >=
          0,
      );
      const errors = await page.evaluate(() => {
        const sidebar = document.querySelector(".dp-sidebar");
        const nav = sidebar.querySelector("nav");
        const rect = (el) => el.getBoundingClientRect();
        const errors = [];
        if (getComputedStyle(nav).position !== "static")
          errors.push("navigation out of flow");
        if (
          document.documentElement.scrollWidth > innerWidth ||
          sidebar.scrollWidth > sidebar.clientWidth
        )
          errors.push("overflow");
        if (
          (!document.querySelector(".dp-backdrop") &&
            rect(sidebar).top <
              rect(document.querySelector("header")).bottom) ||
          rect(sidebar).bottom > innerHeight
        )
          errors.push("sidebar outside available space");
        const items = [
          ...sidebar.querySelectorAll("input,select,small,nav p,nav a"),
        ];
        items.forEach((item, i) => {
          if (i && rect(items[i - 1]).bottom > rect(item).top + 1)
            errors.push("overlap");
          if (item.scrollWidth > item.clientWidth) errors.push("clipped text");
        });
        if (document.querySelectorAll(".dp-tool").length !== 11)
          errors.push("tool count");
        return errors;
      });
      assert.deepEqual(errors, [], String(width));
      if (process.argv[3])
        await page.screenshot({
          path: path.join(process.argv[3], "after-" + width + ".png"),
        });
      await page.select("#dp-env", "local");
      assert.match(
        await page.$eval(".dp-env small", (el) => el.textContent),
        /localhost:8000/,
      );
      await page.select("#dp-env", "hosted");
      await page.type("#dp-search", "Python");
      await page.click('.dp-nav a[href="#dev/doc-python"]');
      await page.waitForFunction(
        () =>
          document.querySelector(".dp-nav a")?.getAttribute("aria-current") ===
          "location",
      );
      const visible = await page.$eval(
        "#doc-python",
        (el) =>
          el.getBoundingClientRect().top >=
          document.querySelector("header").getBoundingClientRect().bottom,
      );
      assert.ok(visible);
      if (drawer)
        assert.equal(
          await page.$eval(".dp-mobile-menu", (el) =>
            el.getAttribute("aria-expanded"),
          ),
          "false",
        );

      await page.evaluate(() => {
        Object.defineProperty(navigator, "clipboard", {
          value: {
            writeText: async (text) => {
              window.copiedCommand = text;
            },
          },
        });
      });
      await page.$eval("#doc-python button", (el) =>
        el.scrollIntoView({ block: "center" }),
      );
      await page.click("#doc-python button");
      await page.waitForFunction(() => Boolean(window.copiedCommand));
      assert.match(await page.evaluate(() => window.copiedCommand), /mcp==/);
      await page.goto(base + "/#dev/doc-tools");
      await page.waitForFunction(
        () =>
          document.querySelector(".dp-nav a[aria-current]")?.hash ===
            "#dev/doc-tools" ||
          document.querySelector("#doc-tools").getBoundingClientRect().top <
            250,
      );
      await page.$eval(".dp-tool", (el) => (el.open = true));
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth === innerWidth,
        ),
      );
      await page.evaluate(() =>
        window.scrollTo(0, document.documentElement.scrollHeight),
      );
      if (width <= 720)
        assert.ok(
          await page.evaluate(
            () =>
              document.querySelector(".dp-footer").getBoundingClientRect()
                .bottom <=
              document.querySelector(".bar nav").getBoundingClientRect().top,
          ),
        );
      await page.close();
      console.log(width + "×" + height + " passed");
    }
  } finally {
    await browser.close();
  }
}
check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
