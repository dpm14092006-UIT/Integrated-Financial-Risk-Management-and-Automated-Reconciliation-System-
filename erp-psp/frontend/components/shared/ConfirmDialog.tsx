"use client";

import { ReactNode, useState } from "react";

import { Button } from "../ui/Button";

interface ConfirmDialogProps {
  trigger: ReactNode;
  title: string;
  description: string;
  onConfirm: () => unknown | Promise<unknown>;
  isLoading?: boolean;
  theme?: "light" | "dark";
}

export default function ConfirmDialog({ trigger, title, description, onConfirm, isLoading, theme = "light" }: ConfirmDialogProps) {
  const [open, setOpen] = useState(false);

  const confirm = async () => {
    await onConfirm();
    setOpen(false);
  };

  return (
    <>
      <span onClick={() => setOpen(true)}>{trigger}</span>
      {open && (
        <div className="dialog-backdrop" role="alertdialog" aria-modal="true">
          <div className="confirm-dialog">
            <h2>{title}</h2>
            <p>{description}</p>
            <div className="dialog-actions">
              <Button theme={theme} variant="secondary" onClick={() => setOpen(false)} disabled={isLoading}>
                Hủy
              </Button>
              <Button theme={theme} variant="primary" onClick={confirm} disabled={isLoading}>
                {isLoading ? "Đang xử lý..." : "Xác nhận"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
