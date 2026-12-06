import type { ReactNode } from 'react';
import type { AttendanceView } from '../types';

interface AttendanceRadarProps { records: readonly AttendanceView[]; onEdit: (record: AttendanceView) => void; busy: boolean }

export function AttendanceRadar({ records, onEdit, busy }: AttendanceRadarProps): ReactNode {
  const measured = records.filter((record) => record.calculation.current_pct !== null);
  const point = (index: number, percent: number): string => {
    const angle = index * Math.PI * 2 / measured.length - Math.PI / 2;
    return `${String(150 + Math.cos(angle) * percent)},${String(150 + Math.sin(angle) * percent)}`;
  };
  return <div className="attendance-overview">
    {measured.length >= 3 ? <svg className="attendance-radar" viewBox="0 0 300 300" role="img" aria-label="Attendance percentage radar. Exact counts and configured targets follow in the table.">
      {[25, 50, 75, 100].map((percent) => <circle key={percent} cx="150" cy="150" r={percent} className="radar-grid" />)}
      {measured.map((record, index) => <g key={record.course_id}>
        <line x1="150" y1="150" x2={point(index, 100).split(',')[0]} y2={point(index, 100).split(',')[1]} className="radar-grid" />
        <text x={point(index, 120).split(',')[0]} y={point(index, 120).split(',')[1]} textAnchor="middle" dominantBaseline="middle"><title>{record.course_id}</title>{index + 1}</text>
      </g>)}
      <polygon points={measured.map((record, index) => point(index, record.min_required_pct)).join(' ')} className="radar-target" />
      <polygon points={measured.map((record, index) => point(index, record.calculation.current_pct ?? 0)).join(' ')} className="radar-current" />
    </svg> : <p className="field-note">Radar needs at least three courses with held classes. The table shows every saved course.</p>}
    {measured.length >= 3 && <p className="field-note">Solid: current attendance. Dashed: each configured target. Numbered axes match the table; courses with no held classes appear only in the table.</p>}
    <div className="attendance-table" role="region" aria-label="Saved course counts" tabIndex={0}>
      <table><caption>Saved counts · entered for your private session</caption>
        <thead><tr><th scope="col">Course</th><th scope="col">Held</th><th scope="col">Attended</th><th scope="col">Current</th><th scope="col">Configured target</th><th scope="col">Recovery</th><th scope="col">Safe absences</th><th scope="col">Margin</th><th scope="col">Edit</th></tr></thead>
        <tbody>{records.map((record) => <tr key={record.course_id}>
          <th scope="row">{measured.length >= 3 && record.calculation.current_pct !== null && <span>{measured.indexOf(record) + 1}. </span>}{record.course_id}</th><td>{record.classes_held}</td><td>{record.classes_attended}</td>
          <td>{record.calculation.current_pct === null ? 'No classes' : `${String(record.calculation.current_pct)}%`}</td>
          <td>{record.min_required_pct}%</td><td>{record.calculation.recovery_classes}</td><td>{record.calculation.safe_absences}</td><td>{record.calculation.margin_classes}</td>
          <td><button type="button" className="text-button" disabled={busy} onClick={() => { onEdit(record); }} aria-label={`Edit ${record.course_id}`}>Edit</button></td>
        </tr>)}</tbody>
      </table>
    </div>
  </div>;
}
