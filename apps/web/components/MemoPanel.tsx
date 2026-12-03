"use client";

import type { MemoPayload } from "@/lib/api";

export function MemoPanel({ memo }: { memo: MemoPayload }) {
  const download = () => {
    const blob = new Blob([memo.markdown], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${memo.symbol}-memo-${memo.as_of}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="panel-pad memo">
      <div className="memo-head">
        <div>
          <div className="eyebrow">Research memo</div>
          <div className="muted mono">
            {memo.symbol} · {memo.as_of} · status <b>{memo.status}</b>
          </div>
        </div>
        <div className="memo-actions">
          <button className="ghost" onClick={download}>
            EXPORT .MD
          </button>
          <a
            className="ghost"
            href={`/api/backend/research/memo/${encodeURIComponent(memo.symbol)}/pdf?as_of=${encodeURIComponent(memo.as_of)}`}
            download={`${memo.symbol}-memo-${memo.as_of}.pdf`}
          >
            EXPORT .PDF
          </a>
        </div>
      </div>
      {memo.disagreements.length > 0 && (
        <div className="note warn">
          {memo.disagreements.map((d) => (
            <div key={d}>⚠ {d}</div>
          ))}
        </div>
      )}
      <pre className="memo-body">{memo.markdown}</pre>
    </div>
  );
}
