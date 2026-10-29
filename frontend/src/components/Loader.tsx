interface Props {
  label?: string;
}

export default function Loader({ label }: Props) {
  return (
    <div className="loader">
      <span className="loader-spinner" />
      {label && <span className="loader-label">{label}</span>}
    </div>
  );
}
