export function SkeletonBlock({ height = 24 }: { height?: number }) {
  return <div className="skeleton" style={{ height }} aria-hidden="true" />;
}
