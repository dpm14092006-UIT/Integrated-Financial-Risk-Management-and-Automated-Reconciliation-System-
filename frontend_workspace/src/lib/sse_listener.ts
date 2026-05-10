type EventHandler = (event: MessageEvent<string>) => void;

type ErrorHandler = (event: Event) => void;

export class LiveRiskListener {
  private source: EventSource | null = null;

  constructor(private url: string) {}

  connect(onMessage: EventHandler, onError?: ErrorHandler) {
    this.source = new EventSource(this.url);
    this.source.onmessage = onMessage;
    if (onError) {
      this.source.onerror = onError;
    }
  }

  close() {
    this.source?.close();
    this.source = null;
  }
}
