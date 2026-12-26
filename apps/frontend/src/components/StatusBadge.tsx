interface StatusBadgeProps {
  label: string;
  tone: 'success' | 'warning' | 'danger' | 'neutral';
}

const TONE_CLASSES: Record<StatusBadgeProps['tone'], string> = {
  success: 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30',
  warning: 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30',
  danger: 'bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30',
  neutral: 'bg-slate-500/15 text-slate-300 ring-1 ring-slate-500/30',
};

export function StatusBadge({ label, tone }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${TONE_CLASSES[tone]}`}
    >
      {label}
    </span>
  );
}
