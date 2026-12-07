import "@testing-library/jest-dom/vitest";

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

if (typeof window !== "undefined") {
  window.ResizeObserver = ResizeObserverStub;
}

if (typeof URL !== "undefined") {
  if (!URL.createObjectURL) {
    URL.createObjectURL = () => "blob:mock-url";
  }
  if (!URL.revokeObjectURL) {
    URL.revokeObjectURL = () => {};
  }
}
