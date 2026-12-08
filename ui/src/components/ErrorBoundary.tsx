import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { Button } from "../ui/Button";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/** STAGE 3: последняя линия UI — не оставлять белый экран при ошибке рендера. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Mary Studio UI error", error, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.error !== null) {
      return (
        <section className="page">
          <div className="panel">
            <h1>Интерфейс столкнулся с ошибкой</h1>
            <p className="alert" role="alert">{this.state.error.message}</p>
            <div className="actions">
              <Button
                variant="approve"
                type="button"
                onClick={() => {
                  this.setState({ error: null });
                  window.location.reload();
                }}
              >
                Перезагрузить
              </Button>
            </div>
          </div>
        </section>
      );
    }
    return this.props.children;
  }
}
