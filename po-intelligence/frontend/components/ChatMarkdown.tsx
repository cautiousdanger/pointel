"use client";

/**
 * Renders chatbot Markdown as real HTML (headings, bold, lists, tables).
 * Also pretty-prints plain Ollama PO dumps (PO:/Customer:/qty=…|desc) without
 * changing backend answer text.
 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function inlineFormat(text: string): string {
  let s = escapeHtml(text);
  // bold **text**
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  // italic _text_ (single underscores, avoid __)
  s = s.replace(/(^|[\s(])_([^_\n]+)_(?=[\s).,]|$)/g, "$1<em>$2</em>");
  // inline code `text`
  s = s.replace(
    /`([^`]+)`/g,
    '<code style="font-size:11px;background:#f1f5f9;padding:1px 4px;border-radius:4px;font-family:ui-monospace,monospace">$1</code>'
  );
  return s;
}

function parseTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((c) => c.trim());
}

function isSeparatorRow(cells: string[]): boolean {
  return (
    cells.length > 0 &&
    cells.every((c) => /^:?-{3,}:?$/.test(c.replace(/\s/g, "")))
  );
}

const QTY_LINE_RE =
  /^(?:[-*•]\s+)?qty\s*=\s*(\S+)\s+unit\s*=\s*(\S+)\s+total\s*=\s*([^|]+?)\s*\|\s*(.+)$/i;

const LABEL_LINE_RE =
  /^(PO(?:\s+number)?|Customer|Vendor|Date|PO date|Currency|Grand total|Amount|Partner|Bill To|Ship To|GST(?:IN)?|PAN|Payment Terms|Status|Source)\s*:\s*(.+)$/i;

const GENERIC_LABEL_RE = /^([A-Za-z][A-Za-z0-9 /&_-]{0,36}):\s+(.+)$/;

function renderTableHtml(headers: string[], rows: string[][]): string {
  const head = headers
    .map(
      (h) =>
        `<th style="border:1px solid #e2e8f0;background:#f1f5f9;padding:6px 8px;text-align:left;white-space:nowrap;font-weight:700;color:#0f172a">${inlineFormat(h)}</th>`
    )
    .join("");
  const body = rows
    .map((row, rIdx) => {
      const bg = rIdx % 2 === 0 ? "#fff" : "#f8fafc";
      const cells = row
        .map(
          (c, cIdx) =>
            `<td style="border:1px solid #e2e8f0;padding:6px 8px;vertical-align:top;background:${bg};${
              cIdx === row.length - 1 ? "min-width:140px" : "white-space:nowrap"
            }">${inlineFormat(c)}</td>`
        )
        .join("");
      return `<tr>${cells}</tr>`;
    })
    .join("");
  return `<div style="overflow-x:auto;margin:8px 0;border-radius:8px;border:1px solid #e2e8f0"><table style="border-collapse:collapse;width:100%;font-size:11.5px"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function renderKvRow(label: string, value: string): string {
  return `<div style="display:flex;gap:8px;align-items:flex-start;margin:3px 0;line-height:1.45"><span style="flex:0 0 auto;font-weight:700;color:#0f172a;min-width:7.5rem">${inlineFormat(
    label
  )}</span><span style="color:#334155;word-break:break-word">${inlineFormat(
    value
  )}</span></div>`;
}

function markdownToHtml(markdown: string): string {
  const lines = (markdown || "").replace(/\r\n/g, "\n").split("\n");
  const html: string[] = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    if (/^---+$/.test(trimmed) || /^\*\*\*+$/.test(trimmed)) {
      html.push(
        '<hr style="border:0;border-top:1px solid #e2e8f0;margin:10px 0" />'
      );
      i += 1;
      continue;
    }

    // Source footer (often italic Markdown)
    if (/^_?Source\s*\(database\)_?\s*:/i.test(trimmed) || /^Source\s*\(database\)\s*:/i.test(trimmed)) {
      html.push(
        `<div style="margin-top:10px;padding-top:8px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b">${inlineFormat(
          trimmed.replace(/^_/, "").replace(/_$/, "")
        )}</div>`
      );
      i += 1;
      continue;
    }

    const heading = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const level = heading[1].length;
      const size = level === 1 ? "15px" : level === 2 ? "14px" : "13px";
      html.push(
        `<div style="font-size:${size};font-weight:700;color:#0f172a;margin:10px 0 6px">${inlineFormat(
          heading[2]
        )}</div>`
      );
      i += 1;
      continue;
    }

    // Plain "PO: …" / "### MATCH n" style section title
    const poHead = trimmed.match(/^(?:#{1,3}\s*)?(?:MATCH\s+\d+\s*[—:-]\s*)?PO\s*:\s*(.+)$/i);
    if (poHead) {
      html.push(
        `<div style="font-size:14px;font-weight:700;color:#0f172a;margin:12px 0 6px;padding:6px 8px;background:#f0fdfa;border-left:3px solid #0f766e;border-radius:0 6px 6px 0">PO <code style="font-size:12px;background:#ccfbf1;padding:1px 5px;border-radius:4px">${escapeHtml(
          poHead[1].trim()
        )}</code></div>`
      );
      i += 1;
      continue;
    }

    if (/^line\s*items\s*:?\s*$/i.test(trimmed)) {
      html.push(
        `<div style="font-size:12px;font-weight:700;color:#0f172a;margin:8px 0 4px;text-transform:uppercase;letter-spacing:0.03em">Line items</div>`
      );
      i += 1;
      continue;
    }

    // Markdown pipe table
    if (trimmed.startsWith("|") && i + 1 < lines.length) {
      const headers = parseTableRow(trimmed);
      const sep = parseTableRow(lines[i + 1].trim());
      if (isSeparatorRow(sep)) {
        const rows: string[][] = [];
        i += 2;
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          rows.push(parseTableRow(lines[i].trim()));
          i += 1;
        }
        html.push(renderTableHtml(headers, rows));
        continue;
      }
    }

    // Plain qty=/unit=/total=|desc lines → table (Ollama lean dump)
    if (QTY_LINE_RE.test(trimmed)) {
      const rows: string[][] = [];
      while (i < lines.length && QTY_LINE_RE.test(lines[i].trim())) {
        const m = lines[i].trim().match(QTY_LINE_RE);
        if (m) {
          rows.push([m[1], m[2], m[3].trim(), m[4].trim()]);
        }
        i += 1;
      }
      html.push(
        renderTableHtml(["Qty", "Unit price", "Line total", "Description"], rows)
      );
      continue;
    }

    // Known / generic Label: value rows
    const known = trimmed.match(LABEL_LINE_RE);
    const generic =
      !known && !trimmed.startsWith("http")
        ? trimmed.match(GENERIC_LABEL_RE)
        : null;
    const kv = known || generic;
    if (kv && !trimmed.startsWith("|") && kv[1].length <= 40) {
      // Avoid treating long prose sentences with a colon as KV
      const label = kv[1].trim();
      const value = kv[2].trim();
      const looksLikeKv =
        label.split(/\s+/).length <= 4 &&
        !/[.!?]$/.test(label) &&
        value.length > 0;
      if (looksLikeKv) {
        const block: string[] = [renderKvRow(label, value)];
        i += 1;
        while (i < lines.length) {
          const t = lines[i].trim();
          if (!t) break;
          if (QTY_LINE_RE.test(t) || t.startsWith("|") || /^#{1,3}\s+/.test(t)) {
            break;
          }
          if (/^line\s*items\s*:?\s*$/i.test(t)) break;
          if (/^(?:#{1,3}\s*)?(?:MATCH\s+\d+\s*[—:-]\s*)?PO\s*:/i.test(t)) break;
          const k2 = t.match(LABEL_LINE_RE) || t.match(GENERIC_LABEL_RE);
          if (
            k2 &&
            k2[1].trim().split(/\s+/).length <= 4 &&
            !/[.!?]$/.test(k2[1].trim())
          ) {
            block.push(renderKvRow(k2[1].trim(), k2[2].trim()));
            i += 1;
            continue;
          }
          break;
        }
        html.push(
          `<div style="margin:4px 0 8px;padding:8px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px">${block.join(
            ""
          )}</div>`
        );
        continue;
      }
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        // If list turns into qty lines, stop and let qty handler run next loop
        if (QTY_LINE_RE.test(lines[i].trim())) break;
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ""));
        i += 1;
      }
      if (items.length) {
        html.push(
          `<ul style="margin:4px 0 8px;padding-left:18px">${items
            .map(
              (item) =>
                `<li style="margin:3px 0;color:#334155">${inlineFormat(item)}</li>`
            )
            .join("")}</ul>`
        );
        continue;
      }
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i += 1;
      }
      html.push(
        `<ol style="margin:4px 0 8px;padding-left:18px">${items
          .map(
            (item) =>
              `<li style="margin:3px 0;color:#334155">${inlineFormat(item)}</li>`
          )
          .join("")}</ol>`
      );
      continue;
    }

    // Paragraph
    const para: string[] = [trimmed];
    i += 1;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().startsWith("|") &&
      !/^#{1,3}\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !/^---+$/.test(lines[i].trim()) &&
      !QTY_LINE_RE.test(lines[i].trim()) &&
      !LABEL_LINE_RE.test(lines[i].trim()) &&
      !/^(?:#{1,3}\s*)?(?:MATCH\s+\d+\s*[—:-]\s*)?PO\s*:/i.test(lines[i].trim()) &&
      !/^line\s*items\s*:?\s*$/i.test(lines[i].trim())
    ) {
      para.push(lines[i].trim());
      i += 1;
    }
    html.push(
      `<p style="margin:4px 0;color:#334155;line-height:1.5">${inlineFormat(
        para.join(" ")
      )}</p>`
    );
  }

  return html.join("") || `<p>${inlineFormat(markdown || "")}</p>`;
}

export function ChatMarkdown({ content }: { content: string }) {
  const html = markdownToHtml(content || "");
  return (
    <div
      className="chat-md"
      style={{ fontSize: "13px", lineHeight: 1.45, color: "#1e293b" }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
