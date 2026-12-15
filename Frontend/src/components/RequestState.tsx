type RequestStateProps = {
  kind: 'loading' | 'error' | 'empty';
  message: string;
  actionLabel?: string;
  onAction?: () => void;
};

export default function RequestState({ kind, message, actionLabel, onAction }: RequestStateProps) {
  const role = kind === 'error' ? 'alert' : 'status';
  return (
    <div className="request-state" role={role} aria-live={kind === 'error' ? 'assertive' : 'polite'}>
      {kind === 'loading' && <span className="state-rule" aria-hidden="true" />}
      <p>{message}</p>
      {actionLabel && onAction && <button className="button-primary" onClick={onAction}>{actionLabel}</button>}
    </div>
  );
}
