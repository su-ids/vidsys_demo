import { useRef, type MouseEvent as ReactMouseEvent } from 'react';

interface Props {
  axis?: 'x' | 'y';
  onResize: (delta: number) => void;
}

/** A thin drag handle between two panels -- vertical bar for resizing
 * column widths (axis="x", the default), horizontal bar for resizing row
 * heights (axis="y"). Reports raw pixel delta as the mouse moves; the
 * parent decides what that delta actually resizes (kept dumb/reusable
 * rather than owning any size state itself). */
export default function ResizeHandle({ axis = 'x', onResize }: Props) {
  const last = useRef(0);

  function handleMouseDown(e: ReactMouseEvent) {
    e.preventDefault();
    last.current = axis === 'x' ? e.clientX : e.clientY;

    function handleMouseMove(ev: MouseEvent) {
      const pos = axis === 'x' ? ev.clientX : ev.clientY;
      const delta = pos - last.current;
      last.current = pos;
      onResize(delta);
    }
    function handleMouseUp() {
      window.removeEventListener('mousemove', handleMouseMove);
      window.removeEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    }

    window.addEventListener('mousemove', handleMouseMove);
    window.addEventListener('mouseup', handleMouseUp);
    document.body.style.cursor = axis === 'x' ? 'col-resize' : 'row-resize';
    document.body.style.userSelect = 'none';
  }

  return <div className={`resize-handle resize-handle-${axis}`} onMouseDown={handleMouseDown} />;
}
