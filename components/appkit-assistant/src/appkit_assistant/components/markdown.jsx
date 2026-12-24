import { createElement } from "react";
import { CopilotChatAssistantMessage } from "@copilotkit/react-core/v2";
import { defaultRehypePlugins } from "streamdown";

// Streamdown redraws an element only if its source position changed. From
// 1.1.10 on, rehype-harden drops all positions, so a growing paragraph would
// stay as it was first drawn. This puts back a position made from the content.
// Code on more than one line is a block for Streamdown, everything else inline.
export function markContent() {
  const mark = (node, parent) => {
    let hash = 7;
    const add = (text) => {
      for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) | 0;
    };
    add(node.value ?? node.tagName ?? "");
    if (node.properties) add(JSON.stringify(node.properties));
    for (const child of node.children ?? []) hash = (hash * 31 + mark(child, node)) | 0;
    const lastLine = node.tagName === "code" && parent?.tagName === "pre" ? 2 : 1;
    node.position ??= { start: { line: 1, column: 1 }, end: { line: lastLine, column: hash } };
    return hash;
  };
  return (tree) => {
    mark(tree);
  };
}

const REHYPE_PLUGINS = [...Object.values(defaultRehypePlugins), markContent];

export function Markdown(props) {
  return createElement(CopilotChatAssistantMessage.MarkdownRenderer, { ...props, rehypePlugins: REHYPE_PLUGINS });
}
