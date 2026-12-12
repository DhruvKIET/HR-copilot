import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, type DemoUser, type Health } from "./api";

/* ------------------------------------------------------------------ identity */

interface DemoState {
  users: DemoUser[];
  user: DemoUser | null;
  userId: string;
  setUserId: (id: string) => void;
  health: Health | null;
  refreshHealth: () => Promise<void>;
  loading: boolean;
  error: string | null;
}

const DemoContext = createContext<DemoState | null>(null);
const STORAGE_KEY = "hr-copilot.demo-user";

export function DemoProvider({ children }: { children: ReactNode }) {
  const [users, setUsers] = useState<DemoUser[]>([]);
  const [userId, setUserIdState] = useState<string>(
    () => localStorage.getItem(STORAGE_KEY) || "u-1001",
  );
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [people, healthStatus] = await Promise.all([api.users(), api.health()]);
        if (cancelled) return;
        setUsers(people);
        setHealth(healthStatus);
        if (people.length && !people.some((person) => person.id === userId)) {
          setUserIdState(people[0].id);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load demo users.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const setUserId = useCallback((id: string) => {
    setUserIdState(id);
    localStorage.setItem(STORAGE_KEY, id);
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health());
    } catch {
      /* health is best-effort */
    }
  }, []);

  const user = useMemo(
    () => users.find((person) => person.id === userId) ?? users[0] ?? null,
    [users, userId],
  );

  const value = useMemo(
    () => ({ users, user, userId: user?.id ?? userId, setUserId, health, refreshHealth, loading, error }),
    [users, user, userId, setUserId, health, refreshHealth, loading, error],
  );

  return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
}

export function useDemo(): DemoState {
  const context = useContext(DemoContext);
  if (!context) throw new Error("useDemo must be used inside DemoProvider");
  return context;
}

/* -------------------------------------------------------------------- toasts */

type ToastTone = "success" | "error" | "info";

interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastState {
  notify: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastState | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const counter = useRef(0);

  const notify = useCallback((message: string, tone: ToastTone = "info") => {
    const id = ++counter.current;
    setToasts((current) => [...current, { id, message, tone }]);
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== id));
    }, 4500);
  }, []);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast-${toast.tone}`}>
            <span className="toast-dot" />
            <span>{toast.message}</span>
            <button
              type="button"
              className="toast-close"
              aria-label="Dismiss notification"
              onClick={() => setToasts((current) => current.filter((item) => item.id !== toast.id))}
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastState {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside ToastProvider");
  return context;
}
