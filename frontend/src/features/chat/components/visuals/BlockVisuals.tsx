import React from "react";

import type {
  CardsVisual,
  CompareVisual,
  MatrixVisual,
  StatsVisual,
  StepsVisual,
} from "../../lib/visualSpec";

/**
 * The visuals that are not a flow: a grid of options, a sequence of phases, a
 * two-axis matrix, a side-by-side comparison, a row of key numbers. Plain
 * semantic HTML (lists, tables), so they read well with a screen reader and
 * reflow on a phone without any scaling.
 */

export const CardsBlock: React.FC<{ spec: CardsVisual }> = ({ spec }) => (
  <ul className="visual-cards" data-count={spec.items.length}>
    {spec.items.map((item, index) => (
      <li
        key={index}
        className="visual-card"
        data-tone={item.tone ?? "neutral"}
      >
        <p className="visual-card-title">{item.title}</p>
        {item.subtitle ? (
          <p className="visual-card-subtitle">{item.subtitle}</p>
        ) : null}
        {item.points ? (
          <ul className="visual-card-points">
            {item.points.map((point, pointIndex) => (
              <li key={pointIndex}>{point}</li>
            ))}
          </ul>
        ) : null}
      </li>
    ))}
  </ul>
);

export const StepsBlock: React.FC<{ spec: StepsVisual }> = ({ spec }) => (
  <ol className="visual-steps" data-count={spec.items.length}>
    {spec.items.map((item, index) => (
      <li key={index} className="visual-step">
        <span className="visual-step-marker" aria-hidden="true">
          {index + 1}
        </span>
        <div className="visual-step-body">
          {item.tag ? <p className="visual-step-tag">{item.tag}</p> : null}
          <p className="visual-step-title">{item.title}</p>
          {item.detail ? (
            <p className="visual-step-detail">{item.detail}</p>
          ) : null}
        </div>
      </li>
    ))}
  </ol>
);

export const MatrixBlock: React.FC<{ spec: MatrixVisual }> = ({ spec }) => {
  const [topLeft, topRight, bottomLeft, bottomRight] = spec.quadrants;
  const quadrant = (
    item: MatrixVisual["quadrants"][number],
    position: string,
  ) => (
    <li
      className="visual-quadrant"
      data-tone={item.tone ?? "neutral"}
      data-position={position}
    >
      <p className="visual-quadrant-title">{item.title}</p>
      {item.detail ? (
        <p className="visual-quadrant-detail">{item.detail}</p>
      ) : null}
    </li>
  );
  return (
    <div className="visual-matrix">
      <p className="visual-matrix-y">
        <span>{spec.y.high}</span>
        <strong>{spec.y.label}</strong>
        <span>{spec.y.low}</span>
      </p>
      <ul className="visual-matrix-grid">
        {quadrant(topLeft, `${spec.y.high} · ${spec.x.low}`)}
        {quadrant(topRight, `${spec.y.high} · ${spec.x.high}`)}
        {quadrant(bottomLeft, `${spec.y.low} · ${spec.x.low}`)}
        {quadrant(bottomRight, `${spec.y.low} · ${spec.x.high}`)}
      </ul>
      <p className="visual-matrix-x">
        <span>{spec.x.low}</span>
        <strong>{spec.x.label}</strong>
        <span>{spec.x.high}</span>
      </p>
    </div>
  );
};

export const CompareBlock: React.FC<{ spec: CompareVisual }> = ({ spec }) => (
  <div className="visual-compare-scroll">
    <table className="visual-compare">
      <thead>
        <tr>
          <td />
          {spec.columns.map((column, index) => (
            <th
              key={index}
              scope="col"
              data-highlight={spec.highlight === index || undefined}
            >
              {column}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {spec.rows.map((row, rowIndex) => (
          <tr key={rowIndex}>
            <th scope="row">{row.label}</th>
            {row.values.map((value, index) => (
              <td
                key={index}
                data-highlight={spec.highlight === index || undefined}
              >
                {value}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

export const StatsBlock: React.FC<{ spec: StatsVisual }> = ({ spec }) => (
  <ul className="visual-stats" data-count={spec.items.length}>
    {spec.items.map((item, index) => (
      <li
        key={index}
        className="visual-stat"
        data-tone={item.tone ?? "neutral"}
      >
        <p className="visual-stat-value">{item.value}</p>
        <p className="visual-stat-label">{item.label}</p>
        {item.detail ? (
          <p className="visual-stat-detail">{item.detail}</p>
        ) : null}
      </li>
    ))}
  </ul>
);
