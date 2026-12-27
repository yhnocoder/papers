import { blocks, type Edition, type Inline } from "@papers/press";

export function noteText(edition: Edition, body: string): string {
  const inline = (items: readonly Inline[]): string =>
    items
      .map((item) => {
        switch (item.type) {
          case "text":
          case "code":
            return item.text;
          case "strong":
          case "mark":
            return inline(item.children);
          case "term":
            return item.label ?? edition.terms[item.id]?.term ?? item.id;
          case "link":
            return item.label;
          case "paper":
            return item.label ?? item.id;
          case "math":
            return "";
        }
      })
      .join("");
  return blocks(body)
    .map((block) => (block.type === "paragraph" || block.type === "heading" ? inline(block.content) : block.type === "list" ? block.items.map(inline).join("") : ""))
    .join("")
    .replace(/\s+/g, "");
}
