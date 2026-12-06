import type { ReactNode } from 'react';
import type { Conflict, ConflictType, Occurrence } from '../types';

interface ConflictBannerProps { conflicts: readonly Conflict[]; occurrences: readonly Occurrence[] }
const labels: Record<ConflictType, string> = {
  exam_exam: 'Exam / exam', exam_lab: 'Exam / lab', lab_lab: 'Lab / lab',
  class_overlap: 'Class overlap', holiday_overlap: 'Holiday overlap',
};

export function campusTime(value: string): string {
  return new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

export function ConflictBanner({ conflicts, occurrences }: ConflictBannerProps): ReactNode {
  if (conflicts.length === 0) return <p className="field-note" role="status">No conflicts in this date window.</p>;
  return <section className="conflict-banner" aria-labelledby="conflict-title"><h3 id="conflict-title">{conflicts.length} schedule {conflicts.length === 1 ? 'conflict' : 'conflicts'}</h3>
    <p>Warnings identify overlaps. A holiday does not cancel an exam or change attendance counts.</p>
    <ul>{conflicts.map((conflict) => <li key={conflict.conflict_id}>
      <strong>{labels[conflict.type]} · {conflict.severity}</strong><span>{campusTime(conflict.starts_at)} – {campusTime(conflict.ends_at)} IST</span>
      <div>{conflict.pair_ids.map((id, index) => {
        const event = occurrences.find((item) => item.occurrence_id === id);
        return event ? <a key={id} href={`#occurrence-${id}`} onClick={() => { document.getElementById(`occurrence-${id}`)?.focus(); }}>{event.title} · {conflict.provenance[index]}</a>
          : <span key={id}>Event changed or left this window. Reload schedule.</span>;
      })}</div>
    </li>)}</ul>
  </section>;
}
