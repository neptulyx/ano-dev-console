// jsdom has no layout engine. The Firefox suite tests tab layout.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
