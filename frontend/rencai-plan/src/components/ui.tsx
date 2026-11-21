import * as Dialog from "@radix-ui/react-dialog";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const buttonStyles = cva(
  "inline-flex h-11 items-center justify-center gap-2 rounded-md px-4 text-sm font-medium transition-opacity duration-150 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40",
  {
    variants: {
      tone: {
        primary: "bg-accent text-accent-fg",
        quiet: "border border-line bg-surface text-ink",
        ghost: "bg-transparent text-ink",
        danger: "border border-danger bg-surface text-danger",
      },
    },
    defaultVariants: { tone: "quiet" },
  },
);

export function Button({
  tone,
  className,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonStyles>) {
  return <button type={type} className={cn(buttonStyles({ tone }), className)} {...props} />;
}

export const fieldClass =
  "h-11 w-full rounded-md border border-line bg-surface px-3 text-sm text-ink outline-none focus:border-accent disabled:bg-inset";

export const areaClass =
  "min-h-24 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-accent disabled:bg-inset";

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm text-muted">{label}</span>
      {children}
    </label>
  );
}

const badgeTone = {
  quiet: "border-line text-muted",
  ok: "border-ok text-ok",
  warn: "border-warn text-warn",
  danger: "border-danger text-danger",
};

export function Badge({ children, tone = "quiet" }: { children: ReactNode; tone?: keyof typeof badgeTone }) {
  return <span className={cn("inline-flex h-7 items-center rounded-md border px-2 text-xs", badgeTone[tone])}>{children}</span>;
}

export function Modal({
  open,
  title,
  onClose,
  children,
  wide = false,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** 表格类内容用宽版，否则横向挤成一团 */
  wide?: boolean;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay fixed inset-0 z-40" />
        <Dialog.Content
          className={cn(
            "modal-in fixed inset-x-4 top-16 z-50 mx-auto max-h-[85dvh] overflow-y-auto rounded-lg border border-line bg-surface p-6 text-ink",
            wide ? "max-w-4xl" : "max-w-lg",
          )}
        >
          <Dialog.Title className="font-serif text-xl font-medium">{title}</Dialog.Title>
          <div className="mt-4">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("rounded-lg border border-line bg-surface p-4", className)}>{children}</section>;
}
