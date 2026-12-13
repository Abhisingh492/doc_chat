import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;
const base = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const LogoIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M7.5 3.5h6.8L19 8.2v10.3a2 2 0 0 1-2 2H7.5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z" />
    <path d="M14 3.7v4.8h4.7M8.5 12h7M8.5 15.5h4.5" />
    <path d="m17.2 13.7.5 1.1 1.1.5-1.1.5-.5 1.1-.5-1.1-1.1-.5 1.1-.5.5-1.1Z" fill="currentColor" stroke="none" />
  </svg>
);
export const UploadIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M12 16V4m0 0-4 4m4-4 4 4" />
    <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
  </svg>
);
export const FileIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
    <path d="M14 3v5h5" />
  </svg>
);
export const SendIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="m5 12 14-7-4 14-3-6-7-1Z" />
    <path d="m12 13 7-8" />
  </svg>
);
export const StopIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <rect x="7" y="7" width="10" height="10" rx="1.5" />
  </svg>
);
export const CheckIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="m5 12.5 4.5 4.5L19 7.5" />
  </svg>
);
export const SkipIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M6 12h12" />
  </svg>
);
export const ThumbUpIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M7 11v9H4v-9zM7 11l4-7a2 2 0 0 1 2 2v4h5.5a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 17.3 20H7" />
  </svg>
);
export const ThumbDownIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M17 13V4h3v9zM17 13l-4 7a2 2 0 0 1-2-2v-4H5.5a2 2 0 0 1-2-2.3l1.2-6A2 2 0 0 1 6.7 4H17" />
  </svg>
);
export const CloseIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M6 6l12 12M18 6 6 18" />
  </svg>
);
export const AlertIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M12 9v4m0 4h.01" />
    <path d="M10.3 3.9 2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
  </svg>
);
export const PlusIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M12 5v14M5 12h14" />
  </svg>
);
export const LockIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <rect x="5" y="10" width="14" height="10" rx="2" />
    <path d="M8 10V7a4 4 0 0 1 8 0v3" />
  </svg>
);
export const SparklesIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="m12 3 .7 2.1A5 5 0 0 0 15.9 8l2.1.7-2.1.7a5 5 0 0 0-3.2 3.2L12 15l-.7-2.4a5 5 0 0 0-3.2-3.2L6 8.7 8.1 8a5 5 0 0 0 3.2-2.9L12 3Z" />
    <path d="m18.5 14 .35 1.1a2.5 2.5 0 0 0 1.55 1.55l1.1.35-1.1.35a2.5 2.5 0 0 0-1.55 1.55L18.5 20l-.35-1.1a2.5 2.5 0 0 0-1.55-1.55L15.5 17l1.1-.35a2.5 2.5 0 0 0 1.55-1.55L18.5 14Z" />
  </svg>
);
export const ArrowRightIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M5 12h14M14 7l5 5-5 5" />
  </svg>
);
export const LayersIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="m12 3-9 5 9 5 9-5-9-5Z" />
    <path d="m3 12 9 5 9-5M3 16l9 5 9-5" />
  </svg>
);

export const GraphIcon = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <rect x="9" y="3" width="6" height="4.5" rx="1.4" />
    <rect x="3" y="16.5" width="6" height="4.5" rx="1.4" />
    <rect x="15" y="16.5" width="6" height="4.5" rx="1.4" />
    <path d="M12 7.5v4.5M6 16.5V14a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v2.5" />
  </svg>
);

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <svg className={`animate-spin motion-reduce:animate-none ${className}`} width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" fill="none" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" fill="none" strokeLinecap="round" />
    </svg>
  );
}
