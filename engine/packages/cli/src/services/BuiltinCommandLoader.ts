/**
 * @license
 * Copyright 2025 Google LLC
 * SPDX-License-Identifier: Apache-2.0
 */

import type { ICommandLoader } from './types.js';
import type { SlashCommand } from '../ui/commands/types.js';
import type { Config } from '@qwen-code/qwen-code-core';
import { clearCommand } from '../ui/commands/clearCommand.js';
import { compressCommand } from '../ui/commands/compressCommand.js';
import { compressFastCommand } from '../ui/commands/compressFastCommand.js';
import { contextCommand } from '../ui/commands/contextCommand.js';
import { goalCommand } from '../ui/commands/goalCommand.js';
import { initCommand } from '../ui/commands/initCommand.js';
import { statsCommand } from '../ui/commands/statsCommand.js';
import { summaryCommand } from '../ui/commands/summaryCommand.js';
import { toolsCommand } from '../ui/commands/toolsCommand.js';

/**
 * Bird: the built-in slash commands of the hardened engine. Only the headless
 * session commands Bird's harness may send are kept (clear, compress,
 * compress-fast, context, goal, init, stats, summary, tools). Commands that
 * opened a browser, reached a vendor service, installed software or drove the
 * removed terminal UI (about, auth, bug, docs, extensions, ide, insight, pr,
 * setup-github, update, voice, ...) were removed with their code.
 */
export class BuiltinCommandLoader implements ICommandLoader {
  constructor(private config: Config | null) {}

  async loadCommands(_signal: AbortSignal): Promise<SlashCommand[]> {
    void this.config;
    const allDefinitions: Array<SlashCommand | null> = [
      clearCommand,
      compressCommand,
      compressFastCommand,
      contextCommand,
      goalCommand,
      initCommand,
      statsCommand,
      summaryCommand,
      toolsCommand,
    ];

    return allDefinitions
      .filter((cmd): cmd is SlashCommand => cmd !== null)
      .map((cmd) => ({
        ...cmd,
        source: 'builtin-command' as const,
        sourceLabel: 'Built-in',
        modelInvocable: false,
        userInvocable: cmd.userInvocable ?? true,
      }));
  }
}
