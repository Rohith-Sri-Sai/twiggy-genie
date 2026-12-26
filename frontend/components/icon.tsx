type IconName = "chevron" | "signin" | "send" | "review" | "dish" | "history";

export function Icon({
  name,
  className = "",
}: {
  name: IconName;
  className?: string;
}) {
  const paths: Record<IconName, React.ReactNode> = {
    chevron: <path d="m9 5 7 7-7 7" />,
    signin: (
      <>
        <path d="M14 4h5v16h-5M3 12h12m-4-4 4 4-4 4" />
      </>
    ),
    send: (
      <>
        <path d="m21 3-7 18-4-7-7-4 18-7ZM10 14l5-5" />
      </>
    ),
    review: (
      <>
        <path d="M8 5H5v16h14V5h-3M9 3h6v4H9zM8 14l3 3 5-6" />
      </>
    ),
    dish: (
      <>
        <path d="M3 18h18M5 18a7 7 0 0 1 14 0M12 9V7M10 7h4M2 21h20" />
      </>
    ),
    history: (
      <>
        <path d="M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v5l3 2" />
      </>
    ),
  };
  return (
    <svg
      className={`ui-icon ${className}`}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {paths[name]}
    </svg>
  );
}
