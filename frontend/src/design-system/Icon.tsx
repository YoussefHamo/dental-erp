/** Icons come from the prototype's sprite (public/sprite.svg), unchanged. */
export function Icon({ name, className }: { name: string; className?: string }) {
  return (
    <svg className={className ? `ico ${className}` : "ico"} aria-hidden="true" focusable="false">
      <use href={`/sprite.svg#ic-${name}`} />
    </svg>
  );
}
