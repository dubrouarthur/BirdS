/**
 * @license
 * Copyright 2026 Qwen Team
 * SPDX-License-Identifier: Apache-2.0
 */

import type { Argv } from 'yargs';

export async function registerTopLevelCommands(
  _parser: Argv,
  _rawArgv: readonly string[],
): Promise<void> {
  // Bird: the hardened engine registers no subcommand (mcp, memory,
  // extensions, auth, hooks, channel, board, serve, daemon, attach, sessions,
  // agents, batch, update and sandbox were removed with their network code).
}
