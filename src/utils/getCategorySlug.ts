import { slugifyStr } from "./slugify";

export const CATEGORY_MAP: Record<
  string,
  { name: string; slug: string; desc: string }
> = {
  "생활경제·제도": {
    name: "생활경제·제도",
    slug: "living-economy",
    desc: "돈과 생활에 바로 닿는 제도와 혜택을 쉽게 정리합니다.",
  },
  "뉴스·거시경제": {
    name: "뉴스·거시경제",
    slug: "news-macro",
    desc: "요즘 경제 뉴스가 내 지갑에 어떤 뜻인지 풀어봅니다.",
  },
  "산업·테크": {
    name: "산업·테크",
    slug: "industry-tech",
    desc: "기업과 기술이 바뀌는 흐름을 가볍게 따라갑니다.",
  },
};

export const getCategorySlug = (categoryName: string): string => {
  return CATEGORY_MAP[categoryName]?.slug || slugifyStr(categoryName);
};

export const getCategoryFromSlug = (slug: string) => {
  const found = Object.entries(CATEGORY_MAP).find(([_, v]) => v.slug === slug);
  if (found) {
    return { key: found[0], ...found[1] };
  }
  return null;
};
