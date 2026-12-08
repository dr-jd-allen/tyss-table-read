import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

interface ModalDialogProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  maxWidth?: string;
}

/**
 * Native <dialog> modal following Modern Web Guidance:
 * - Uses showModal() + closedby="any" (no redundant role="dialog" or aria-modal)
 * - Uses <h1> referenced by aria-labelledby
 * - Includes pointer outside-bounds fallback when HTMLDialogElement.prototype.closedBy is unsupported
 */
export function ModalDialog({ open, title, onClose, children, maxWidth }: ModalDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;

    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;

    const handleClose = () => {
      dlg.returnValue = '';
      onClose();
    };
    dlg.addEventListener('close', handleClose);

    // Fallback for browsers without native <dialog closedby="any">
    let removeFallback: (() => void) | undefined;
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      let pressedOutside = false;
      const isOutside = (e: PointerEvent) => {
        const r = dlg.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      const onDown = (e: PointerEvent) => {
        pressedOutside = isOutside(e);
      };
      const onUp = (e: PointerEvent) => {
        if (pressedOutside && isOutside(e)) {
          dlg.close();
        }
      };
      dlg.addEventListener('pointerdown', onDown);
      dlg.addEventListener('pointerup', onUp);
      removeFallback = () => {
        dlg.removeEventListener('pointerdown', onDown);
        dlg.removeEventListener('pointerup', onUp);
      };
    }

    return () => {
      dlg.removeEventListener('close', handleClose);
      removeFallback?.();
    };
  }, [onClose]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      style={maxWidth ? { maxWidth } : undefined}
      {...({ closedby: 'any' } as React.DialogHTMLAttributes<HTMLDialogElement>)}
    >
      <div className="modal-header">
        <h1 id={titleId}>{title}</h1>
        <button type="button" className="btn btn-sm" onClick={() => dialogRef.current?.close()} aria-label="Close dialog">
          <X size={15} /> Close
        </button>
      </div>
      <div className="modal-body">{children}</div>
    </dialog>
  );
}
