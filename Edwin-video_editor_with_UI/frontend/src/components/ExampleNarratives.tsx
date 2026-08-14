interface Props {
  narratives: string[];
  disabled: boolean;
  onSelect: (narrative: string) => void;
}

export default function ExampleNarratives({ narratives, disabled, onSelect }: Props) {
  if (narratives.length === 0) return null;

  return (
    <div className="example-narratives">
      <span className="example-narratives-label">Try one of these:</span>
      {narratives.map((n, i) => (
        <button
          key={i}
          className="example-chip"
          disabled={disabled}
          title={n}
          onClick={() => onSelect(n)}
        >
          {n.split(' ').slice(0, 4).join(' ')}…
        </button>
      ))}
    </div>
  );
}
