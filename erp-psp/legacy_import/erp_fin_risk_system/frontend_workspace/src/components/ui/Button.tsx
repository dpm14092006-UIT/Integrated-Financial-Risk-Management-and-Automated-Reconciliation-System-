type ButtonProps = {
  label: string;
  onClick?: () => void;
};

export default function Button({ label, onClick }: ButtonProps) {
  return (
    <button
      onClick={onClick}
      style={{
        background: "#1b5c4a",
        color: "#fffaf2",
        border: "none",
        padding: "8px 14px",
        borderRadius: 10,
        cursor: "pointer"
      }}
    >
      {label}
    </button>
  );
}
