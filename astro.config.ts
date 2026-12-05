import {
  defineConfig,
  envField,
  fontProviders,
  svgoOptimizer,
} from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import mdx from "@astrojs/mdx";
import sitemap from "@astrojs/sitemap";
import { unified } from "@astrojs/markdown-remark";
import remarkToc from "remark-toc";
import remarkCollapse from "remark-collapse";
import rehypeCallouts from "rehype-callouts";
import {
  transformerNotationDiff,
  transformerNotationHighlight,
  transformerNotationWordHighlight,
} from "@shikijs/transformers";
import { transformerFileName } from "./src/utils/transformers/fileName";
import { quantAdvisorVitePlugin } from "./src/utils/quantDevMiddleware";
import config from "./astro-paper.config";

export default defineConfig({
  site: config.site.url,
  trailingSlash: "always",
  redirects: {
    "/news-macro": "/category/news-macro/",
    "/economy-basics": "/category/economy-basics/",
    "/report-lab": "/category/report-lab/",
    "/chart-analysis": "/category/chart-analysis/",
    "/rss.xml/": "/rss.xml",
    "/fed-rate-cut-2026-global-liquidity": "/posts/us-interest-rate-yen-carry-china-supply-chain-kospi/",
    "/bigtech-fcf-shareholder-return": "/posts/ai-datacenter-power-demand-2040-utility-grid/",
    "/ai-semiconductor-hbm-roadmap": "/posts/semiconductor-decoupling-nvidia-samsung-sk-hynix/",
    "/posts/broker-report-market-closing-roundup-2026-09-10": "/posts/",
  },
  integrations: [
    mdx(),
    sitemap({
      filter: page => {
        if (page.includes("/tags/") || page.endsWith("/tags") || page.endsWith("/tags/")) return false;
        if (page.includes("/category/") || page.endsWith("/category") || page.endsWith("/category/")) return false;
        if (page.includes("/chart/") || page.endsWith("/chart") || page.endsWith("/chart/")) return false;
        if (page.includes("/search/") || page.endsWith("/search") || page.endsWith("/search/")) return false;
        if (page.includes("/advisor/") || page.endsWith("/advisor") || page.endsWith("/advisor/")) return false;
        if (page.includes("/crypto-bot/") || page.endsWith("/crypto-bot") || page.endsWith("/crypto-bot/")) return false;
        if (/\/posts\/\d+\/?$/.test(page)) return false;
        if (config.features?.showArchives === false && page.endsWith("/archives/")) return false;
        return true;
      },
    }),
  ],
  i18n: {
    locales: ["en", "ko"],
    defaultLocale: "ko",
    routing: {
      prefixDefaultLocale: false,
    },
  },
  markdown: {
    processor: unified({
      remarkPlugins: [
        remarkToc,
        [remarkCollapse, { test: "Table of contents" }],
      ],
      rehypePlugins: [rehypeCallouts],
    }),
    shikiConfig: {
      themes: { light: "min-light", dark: "night-owl" },
      defaultColor: false,
      wrap: false,
      transformers: [
        transformerFileName({ style: "v2", hideDot: false }),
        transformerNotationHighlight(),
        transformerNotationWordHighlight(),
        transformerNotationDiff({ matchAlgorithm: "v3" }),
      ],
    },
  },
  vite: {
    plugins: [tailwindcss(), quantAdvisorVitePlugin()],
  },
  fonts: [
    {
      name: "Google Sans Code",
      cssVariable: "--font-google-sans-code",
      provider: fontProviders.google(),
      fallbacks: ["monospace"],
      weights: [300, 400, 500, 600, 700],
      styles: ["normal", "italic"],
      formats: ["woff", "ttf"],
    },
    {
      name: "Noto Sans KR",
      cssVariable: "--font-noto-sans-kr",
      provider: fontProviders.google(),
      fallbacks: ["sans-serif"],
      weights: [400, 700],
      styles: ["normal"],
      formats: ["woff", "ttf"],
    },
  ],
  env: {
    schema: {
      PUBLIC_GOOGLE_SITE_VERIFICATION: envField.string({
        access: "public",
        context: "client",
        optional: true,
      }),
    },
  },
  experimental: {
    svgOptimizer: svgoOptimizer(),
  },
});
