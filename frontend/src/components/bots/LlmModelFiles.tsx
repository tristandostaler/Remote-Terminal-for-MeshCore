import { useCallback, useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';

import { api } from '../../api';
import type { Bot, LlmDownload, LlmDownloads } from '../../types';
import { Button } from '../ui/button';
import { toast } from '../ui/sonner';

function formatSize(bytes: number): string {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

function statusOf(model: LlmDownload): string {
  if (model.active) return 'being downloaded or loaded';
  if (model.partial) return 'unfinished download';
  if (model.used_by.length > 0) return `used by ${model.used_by.join(', ')}`;
  return model.loaded ? 'not used, still in memory' : 'not used';
}

/**
 * The model files the tinyllm bot has downloaded, so an operator can get the disk
 * space back after trying a few. `savedBot` is the stored bot: saving another model
 * or switching the bot off changes which files are in use, so the list reloads.
 */
export function LlmModelFiles({ savedBot }: { savedBot: Bot }) {
  const [downloads, setDownloads] = useState<LlmDownloads | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setDownloads(await api.getLlmModels());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not list the models');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, savedBot.updated_at, savedBot.enabled]);

  const handleDelete = async (model: LlmDownload) => {
    const size = formatSize(model.size_bytes);
    if (
      !window.confirm(
        `Delete ${model.name} (${size}) from the server? It is downloaded again if you pick it later.`
      )
    ) {
      return;
    }
    setDeleting(`${model.folder}/${model.filename}`);
    try {
      const { freed_bytes } = await api.deleteLlmModel(model.folder, model.filename);
      toast.success(`${model.name} deleted, ${formatSize(freed_bytes)} freed`);
    } catch (err) {
      toast.error('Could not delete the model', {
        description: err instanceof Error ? err.message : undefined,
      });
    } finally {
      setDeleting(null);
      await load();
    }
  };

  const models = downloads?.models ?? [];
  const total = models.reduce((sum, model) => sum + model.size_bytes, 0);

  return (
    <div className="mt-5 border border-border rounded-lg p-3.5">
      <div className="text-sm font-semibold">Downloaded models</div>
      <p className="text-[0.6875rem] text-muted-foreground mt-0.5 mb-2">
        {models.length > 0 && `${formatSize(total)} on the server's disk. `}
        {downloads?.free_bytes != null && `${formatSize(downloads.free_bytes)} free. `}
        To delete the model in use, save another one or disable the bot first.
      </p>
      {error && <p className="text-xs text-destructive">{error}</p>}
      {downloads && models.length === 0 && (
        <p className="text-xs text-muted-foreground">No model downloaded yet.</p>
      )}
      <ul className="flex flex-col gap-1.5">
        {models.map((model) => {
          const id = `${model.folder}/${model.filename}`;
          return (
            <li key={id} className="flex items-center gap-2">
              <div className="min-w-0 flex-1">
                <div className="text-[0.8125rem] truncate" title={model.filename}>
                  {model.name}
                </div>
                <div className="text-[0.6875rem] text-muted-foreground">
                  {formatSize(model.size_bytes)}, {statusOf(model)}
                </div>
              </div>
              {!model.active && model.used_by.length === 0 && (
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7"
                  disabled={deleting !== null}
                  onClick={() => void handleDelete(model)}
                  aria-label={`Delete ${model.name}${model.partial ? ' (unfinished)' : ''}`}
                >
                  <Trash2 className="h-3.5 w-3.5 mr-1" />
                  {deleting === id ? 'Deleting…' : 'Delete'}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
