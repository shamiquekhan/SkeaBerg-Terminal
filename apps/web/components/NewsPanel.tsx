"use client";

import type { SentimentPayload } from "@/lib/api";

export function NewsPanel({ sentiment }: { sentiment: SentimentPayload }) {
  const score = sentiment.score;
  const tone = score === null ? "flat" : score > 0.1 ? "pos" : score < -0.1 ? "neg" : "flat";

  return (
    <div className="panel-pad">
      <div className="regime-head">
        <div>
          <div className="eyebrow">News sentiment · {sentiment.model_version}</div>
          <div className={`regime-label ${tone}`}>
            {sentiment.article_count === 0 ? "No coverage" : score === null ? "—" : score.toFixed(2)}
          </div>
          <div className="muted mono">
            {sentiment.article_count} article{sentiment.article_count === 1 ? "" : "s"} · effective n {sentiment.effective_n ?? "—"} · dispersion{" "}
            {sentiment.dispersion ?? "—"}
          </div>
        </div>
        <div className="label-counts">
          {Object.entries(sentiment.label_counts).map(([label, n]) => (
            <span key={label} className={`chip ${label}`}>
              {label} {n}
            </span>
          ))}
        </div>
      </div>

      {sentiment.coverage_note && <div className="note warn">{sentiment.coverage_note}</div>}

      {sentiment.article_count > 0 && (
        <div className="list">
          {sentiment.top_articles.map((a) => (
            <a key={a.url} href={a.url} target="_blank" rel="noreferrer" className="article">
              <span className={`dot ${a.label}`} />
              <span className="article-title">{a.title}</span>
              <span className="article-meta mono">
                {a.publisher} · {a.published_at.slice(0, 10)} · {a.directional.toFixed(2)}
              </span>
            </a>
          ))}
        </div>
      )}

      <div className="note mono">
        uncertain share {sentiment.uncertain_share === null ? "—" : `${(sentiment.uncertain_share * 100).toFixed(1)}%`} ·
        correlation with returns is not implied
      </div>
    </div>
  );
}
