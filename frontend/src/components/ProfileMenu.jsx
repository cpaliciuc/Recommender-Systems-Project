import { useEffect, useRef, useState } from 'react';
import { IconExit, IconGauge, IconSliders } from './Icons';

/**
 * The listener's account menu.
 *
 * The top bar carries the same items on every screen: the brand, the nav
 * and this. Everything secondary - the evaluation, the taste settings, the
 * sign out - lives behind the avatar, so the nav never moves when the
 * page underneath it changes.
 */
export default function ProfileMenu({
  name = '',
  email = '',
  onOpenEval,
  onEditTaste,
  onSignOut,
}) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);

  const initial = String(name || email || '?').trim().charAt(0).toUpperCase();

  useEffect(() => {
    if (!open) return undefined;

    function handlePointerDown(event) {
      if (wrapRef.current && !wrapRef.current.contains(event.target)) {
        setOpen(false);
      }
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') setOpen(false);
    }

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  function run(action) {
    setOpen(false);
    action?.();
  }

  return (
    <div className="profile-menu" ref={wrapRef}>
      <button
        type="button"
        className="profile-menu__avatar"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={name ? `Account: ${name}` : 'Account'}
        title={name || email || 'Account'}
        onClick={() => setOpen((current) => !current)}
      >
        {initial}
      </button>

      {open && (
        <div className="profile-menu__panel" role="menu">
          <div className="profile-menu__id">
            <span className="profile-menu__name">{name || 'Listener'}</span>
            {email && <span className="profile-menu__mail">{email}</span>}
          </div>

          <button type="button" role="menuitem" onClick={() => run(onOpenEval)}>
            <IconGauge width={15} height={15} />
            <span>How am I doing?</span>
          </button>
          <button type="button" role="menuitem" onClick={() => run(onEditTaste)}>
            <IconSliders width={15} height={15} />
            <span>Tune your taste</span>
          </button>

          <div className="profile-menu__rule" />

          <button
            type="button"
            role="menuitem"
            className="profile-menu__signout"
            onClick={() => run(onSignOut)}
          >
            <IconExit width={15} height={15} />
            <span>Sign out</span>
          </button>
        </div>
      )}
    </div>
  );
}
