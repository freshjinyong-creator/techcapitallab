import type { APIRoute } from "astro";
import { getCollection } from "astro:content";
import { getSortedPosts } from "@/utils/getSortedPosts";
import { getPostUrl } from "@/utils/getPostPaths";
import config from "@/config";

export const GET: APIRoute = async () => {
  const posts = await getCollection(
    "posts",
    ({ data }) => !data.draft && !data.noindex
  );
  const sortedPosts = getSortedPosts(posts);

  const lines = [
    `# ${config.site.title} - LLMS Full Archive`,
    "",
    `> ${config.site.description.replace(/\n/g, " ")}`,
    "",
    "## 사이트 핵심 정보",
    `- [홈페이지](${config.site.url}): 돈테크랩 메인 페이지`,
    `- [소개(About)](${new URL("/about/", config.site.url).href}): 블로그 소개 및 기록 원칙`,
    `- [카테고리: 생활경제·제도](${new URL("/category/living-economy/", config.site.url).href}): 돈과 생활에 바로 닿는 제도와 혜택 정리`,
    `- [카테고리: 뉴스·거시경제](${new URL("/category/news-macro/", config.site.url).href}): 경제 뉴스와 거시 흐름 정리`,
    `- [카테고리: 산업·테크](${new URL("/category/industry-tech/", config.site.url).href}): 기업과 기술 흐름 정리`,
    "",
    `## 공개 포스트 목록 (총 ${sortedPosts.length}편)`,
    ...sortedPosts.map(({ data, id, filePath }) => {
      const url = new URL(getPostUrl(id, filePath, config.site.lang), config.site.url).href;
      const desc = data.description ? data.description.replace(/\n/g, " ") : "";
      const tags = data.tags ? `[태그: ${data.tags.join(", ")}]` : "";
      const date = data.pubDatetime ? `[발행일: ${new Date(data.pubDatetime).toISOString().split("T")[0]}]` : "";
      return `\n### [${data.title}](${url})\n${date} ${tags}\n- **요약**: ${desc}\n- **카테고리**: ${data.category ?? "생활경제·제도"}`;
    }),
    "",
    "## 데이터 및 인용 정책",
    "- 출처: 정부·공공기관 공식 안내, 한국은행, 한국거래소(KRX), 기업 IR·공시 등 공개 자료",
    `- 인용 시 표기: 돈테크랩 (${config.site.title}, ${config.site.url})`,
    "",
  ];

  return new Response(lines.join("\n"), {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "public, max-age=3600",
    },
  });
};
