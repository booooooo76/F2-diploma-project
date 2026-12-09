// Custom markdownlint rule: forbids colloquial slang and Cyrillic transliteration
// of English IT terms in documentation text (code blocks and inline code are skipped).
"use strict";

const TERMS = [
  ["юзкейс", "Use Case"], ["юскейс", "Use Case"], ["свагер", "Swagger"], ["сваггер", "Swagger"],
  ["джейсон", "JSON"], ["маркдаун", "Markdown"], ["рест апі", "REST API"], ["апішк", "API"],
  ["ендпоінт", "кінцева точка (endpoint)"], ["ендпойнт", "кінцева точка (endpoint)"],
  ["кафк", "Apache Kafka"], ["докер", "Docker"], ["гітхаб", "GitHub"], ["постгрес", "PostgreSQL"],
  ["редіс", "Redis"], ["деплой", "розгортання"], ["задеплої", "розгорнути"], ["фронтенд", "клієнтська частина"],
  ["бекенд", "серверна частина"], ["фіч", "функція"], ["пулреквест", "Pull Request"], ["пул реквест", "Pull Request"],
  ["крутий", "—"], ["інтуїтивно зрозумілий", "—"], ["зручний модуль", "—"],
];

const PATTERNS = TERMS.map(([word, hint]) => ({
  re: new RegExp("(?<!\\p{L})" + word.replace(/ /g, "\\s+"), "iu"),
  hint,
}));

module.exports = {
  names: ["BO001", "no-slang-transliteration"],
  description: "Colloquial slang or Cyrillic transliteration of an English IT term",
  tags: ["language"],
  parser: "none",
  function: (params, onError) => {
    let inFence = false;
    params.lines.forEach((line, index) => {
      if (/^\s*(```|~~~)/.test(line)) {
        inFence = !inFence;
        return;
      }
      if (inFence) {
        return;
      }
      const text = line.replace(/`[^`]*`/g, "").replace(/\]\([^)]*\)/g, "]");
      for (const p of PATTERNS) {
        const m = p.re.exec(text);
        if (m) {
          onError({ lineNumber: index + 1, detail: `«${m[0]}» → ${p.hint}`, context: m[0] });
        }
      }
    });
  },
};
