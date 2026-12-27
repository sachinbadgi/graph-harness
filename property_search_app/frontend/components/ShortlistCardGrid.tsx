import React from 'react';

export interface ShortlistCardItem {
  parcelId: string;
  taluka: string;
  totalLakhs: number;
  score: number;
}

export interface ShortlistCardGridProps {
  items: ShortlistCardItem[];
}

export const ShortlistCardGrid: React.FC<ShortlistCardGridProps> = ({ items }) => (
  <div data-testid="shortlist-card-grid">
    {items.map((item) => (
      <article key={item.parcelId}>
        <h4>{item.parcelId}</h4>
        <p>
          {item.taluka} — ₹{item.totalLakhs}L (Score: {item.score})
        </p>
      </article>
    ))}
  </div>
);
