import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "./icons";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "approve";

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  iconRight,
  loading = false,
  children,
  className,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  icon?: IconName;
  iconRight?: IconName;
  loading?: boolean;
  children: ReactNode;
}) {
  const classes = [
    "ms-button",
    `ms-button--${variant}`,
    `ms-button--${size}`,
    loading ? "is-loading" : "",
    className ?? "",
  ].filter(Boolean).join(" ");
  return (
    <button className={classes} disabled={disabled || loading} aria-busy={loading || undefined} {...props}>
      {loading ? <span className="ms-spinner" aria-hidden="true" /> : icon !== undefined ? <Icon name={icon} size={16} /> : null}
      <span>{children}</span>
      {iconRight !== undefined && <Icon name={iconRight} size={16} />}
    </button>
  );
}
