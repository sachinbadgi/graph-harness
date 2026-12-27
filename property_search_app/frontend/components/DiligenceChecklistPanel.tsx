import React from 'react';

export interface DiligenceChecklistPanelProps {
  parcelId: string;
  verdict?: string;
  missingWitnesses?: string[];
}

export const DiligenceChecklistPanel: React.FC<DiligenceChecklistPanelProps> = ({
  parcelId,
  verdict = 'PENDING',
  missingWitnesses = [],
}) => (
  <section data-testid="diligence-checklist-panel" aria-label={`Diligence for ${parcelId}`}>
    <h3>Diligence Verdict: {verdict}</h3>
    {missingWitnesses.length > 0 && (
      <ul>
        {missingWitnesses.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    )}
  </section>
);
