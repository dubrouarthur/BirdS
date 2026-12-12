/**
 * @license
 * Copyright 2026 Qwen Code
 * SPDX-License-Identifier: Apache-2.0
 */

import type { Config } from '@qwen-code/qwen-code-core';

/**
 * Bird: startup prefetches of the hardened engine.
 *
 * Upstream warmed TCP/TLS connections to vendor API hosts (preconnect) and,
 * after the terminal UI painted, ran the npm update check, the IDE connection,
 * the telemetry start and the provider batch auto-collect. All of that was
 * removed: the engine opens no connection before the first model request,
 * which goes only to the base URL given by Bird's settings.
 */
export function startEarlyStartupPrefetches(_config: Config): void {}
