/**
 * @license
 * Copyright 2025 Google LLC
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * Bird: telemetry facade of the hardened engine.
 *
 * The OpenTelemetry SDK, its OTLP (HTTP/gRPC) and file exporters and the
 * http/undici instrumentations (which injected trace headers into every
 * outgoing request) were removed from the code. The engine never exports
 * traces, logs or metrics; the in-process counters (`uiTelemetry`) stay local.
 * Every function keeps its signature so callers need no change.
 */

import type { TelemetryRuntimeConfig } from './runtime-config.js';

export function isTelemetrySdkInitialized(): boolean {
  return false;
}

export function initializeTelemetry(
  _config: TelemetryRuntimeConfig,
): Promise<void> {
  return Promise.resolve();
}

export function refreshSessionContext(_sessionId: string): void {}

export function shutdownTelemetry(): Promise<void> {
  return Promise.resolve();
}

export async function forceFlushMetrics(): Promise<void> {}
