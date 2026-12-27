// How much of a whole is done. The numbers beside it say the same, so it is hidden from screen readers.
export default function ProgressBar({ completed, total }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted" aria-hidden="true">
      <div className="h-full rounded-full bg-chart-1" style={{ width: `${total ? (100 * completed) / total : 0}%` }} />
    </div>
  );
}
