import { cn } from '../../utils/cn.js';

const VARIANT_CLASSES = {
  primary: 'bg-[#2563EB] text-white hover:bg-[#1D4ED8] border border-transparent shadow-xs',
  secondary: 'bg-white text-[#111827] border border-slate-200 hover:bg-slate-50',
  ghost: 'bg-transparent text-[#475569] hover:text-[#111827] hover:bg-slate-100 border border-transparent',
  danger: 'bg-[#DC2626] text-white hover:bg-[#B91C1C] border border-transparent',
  outline: 'bg-transparent text-[#2563EB] border border-[#2563EB]/30 hover:bg-[#EFF6FF]',
};

const SIZE_CLASSES = {
  sm: 'h-8 px-3 text-xs rounded-md',
  md: 'h-9 px-4 text-sm rounded-lg',
  lg: 'h-10 px-5 text-sm rounded-lg',
  icon: 'h-9 w-9 p-0 rounded-lg justify-center',
};

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  className,
  type = 'button',
  disabled = false,
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled}
      className={cn(
        'inline-flex items-center gap-2 font-medium whitespace-nowrap shrink-0 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/40 disabled:opacity-50 disabled:pointer-events-none cursor-pointer',
        VARIANT_CLASSES[variant] || VARIANT_CLASSES.primary,
        SIZE_CLASSES[size] || SIZE_CLASSES.md,
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}
