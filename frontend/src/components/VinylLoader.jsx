/**
 * A record spinning while something loads.
 *
 * The disc is the app's mark - the same one the brand button spins - so
 * a page that is waiting looks like a record on a turntable rather than
 * a row of grey text.
 */
export default function VinylLoader({ label = 'Loading…', size = 'md' }) {
  return (
    <div className={`vinyl-loader vinyl-loader--${size}`} role="status">
      <span className="vinyl-loader__disc" aria-hidden="true" />
      <p className="vinyl-loader__label note">{label}</p>
    </div>
  );
}
