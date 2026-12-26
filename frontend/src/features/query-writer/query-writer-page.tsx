import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";

import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Input } from "@/components/ui/input";
import { Pagination } from "@/components/ui/pagination";
import { Panel, PanelBody, PanelHead } from "@/components/ui/panel";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { StatusPill, type StatusPillTone } from "@/components/ui/status-pill";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { downloadReportExport } from "@/features/reporting/api";
import { reportExportStatusQueryOptions } from "@/features/reporting/queries";
import { ApiError } from "@/lib/api/client";
import {
  viewCubeFor,
  createQueryExport,
  createSavedQuery,
  deleteSavedQuery,
  extractPlaceholders,
  queryErrorMessage,
  runQuery,
  shareSavedQuery,
  updateSavedQuery,
  type BuilderDefinition,
  type QueryExportCreate,
  type QueryMode,
  type QueryRunCreate,
  type QueryRunHistoryOut,
  type QueryRunOut,
  type QuerySchemaOut,
  type SavedQueryCreate,
  type SavedQueryOut,
  type SavedQueryUpdate,
} from "./api";
import {
  emptyBuilderState,
  fromBuilderDefinition,
  toBuilderDefinition,
  validateBuilderState,
  type BuilderState,
} from "./builder";
import { BuilderPanel } from "./builder-panel";
import {
  queryRunsQueryOptions,
  querySchemaQueryOptions,
  queryWriterKeys,
  savedQueriesQueryOptions,
} from "./queries";
import { SqlEditor } from "./sql-editor";
import { sentenceCase } from "@/lib/wording";

export interface QueryWriterPageProps {
  canRun: boolean;
  canSave: boolean;
  canManage: boolean;
  userId: string;
}

const FALLBACK_LIMITS = { default_limit: 1000, max_limit: 5000, timeout_ms: 30000 };
const RESULTS_PAGE_SIZE = 50;
const NUMERIC_CELL = /^-?\d+(\.\d+)?$/;

function formatTimestamp(iso: string): string {
  return iso.replace("T", " ").slice(0, 16);
}

function outcomeTone(outcome: string): StatusPillTone {
  if (outcome === "SUCCEEDED") {
    return "success";
  }
  if (outcome === "BLOCKED" || outcome === "TIMEOUT") {
    return "warning";
  }
  return "danger";
}

function formatCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

function isNumericColumn(rows: Record<string, unknown>[], key: string): boolean {
  let seen = false;
  for (const row of rows) {
    const value = row[key];
    if (value === null || value === undefined) {
      continue;
    }
    seen = true;
    if (typeof value === "number") {
      continue;
    }
    if (typeof value === "string" && NUMERIC_CELL.test(value)) {
      continue;
    }
    return false;
  }
  return seen;
}

function ResultsGrid({ result }: { result: QueryRunOut }) {
  const [page, setPage] = useState(1);
  const numericKeys = new Set(
    result.columns.filter((key) => isNumericColumn(result.rows, key)),
  );
  const columns: DataTableColumn<{
    __key: string;
    values: Record<string, unknown>;
  }>[] = result.columns.map((key) => ({
    key,
    header: key,
    numeric: numericKeys.has(key),
    render: (row) => formatCell(row.values[key]),
  }));
  const start = (page - 1) * RESULTS_PAGE_SIZE;
  const pageRows = result.rows
    .slice(start, start + RESULTS_PAGE_SIZE)
    .map((values, index) => ({ __key: String(start + index), values }));
  return (
    <>
      <div data-testid="qw-results-table">
        <DataTable
          columns={columns}
          rows={pageRows}
          getRowKey={(row) => row.__key}
          caption="Query results. Values are read-only; export to CSV for the full result."
          emptyTitle="No rows"
          emptyMessage="The query returned no rows."
        />
      </div>
      <Pagination
        page={page}
        pageSize={RESULTS_PAGE_SIZE}
        total={result.rows.length}
        onPageChange={setPage}
        unit="Rows"
      />
    </>
  );
}

function QueryExportStatus({ exportId }: { exportId: string }) {
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const statusQuery = useQuery(reportExportStatusQueryOptions(exportId));
  const status = statusQuery.data;

  const onDownload = async () => {
    setDownloadError(null);
    setDownloading(true);
    try {
      const { blob, filename } = await downloadReportExport(
        exportId,
        `custom_query-${exportId}.csv`,
      );
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      if (error instanceof ApiError && error.status === 410) {
        setDownloadError("This export has expired. Run the export again.");
      } else if (error instanceof ApiError && error.status === 409) {
        setDownloadError("The export has not finished yet.");
      } else {
        setDownloadError(
          queryErrorMessage(error, "The export download failed."),
        );
      }
    } finally {
      setDownloading(false);
    }
  };

  if (statusQuery.isError) {
    return (
      <div
        className="error-state"
        role="alert"
        data-testid="qw-export-status"
      >
        {" "}
        {queryErrorMessage(
          statusQuery.error,
          "The export status could not be loaded.",
        )}
      </div>
    );
  }
  if (!status) {
    return (
      <div className="loading-line" role="status" data-testid="qw-export-status">
        Export queued
      </div>
    );
  }
  if (status.status === "FAILED") {
    return (
      <div
        className="error-state"
        role="alert"
        data-testid="qw-export-status"
      >
        Export failed{status.error ? ` — ${status.error}` : "."}
      </div>
    );
  }
  if (status.status === "SUCCEEDED") {
    return (
      <div className="bulk-bar" data-testid="qw-export-status">
        <span>
          Export ready (as at export time)
          {status.rows !== null ? ` · ${status.rows} rows` : ""}
          {status.expires_at ? ` · Expires ${status.expires_at.slice(0, 10)}` : ""}
        </span>
        <span className="filter-actions">
          {downloadError ? (
            <span role="alert" data-testid="qw-download-error">
              {downloadError}
            </span>
          ) : null}
          <Button
            size="sm"
            disabled={downloading}
            onClick={() => void onDownload()}
            data-testid="qw-export-download"
          >
            {downloading ? "Downloading…" : "Download"}
          </Button>
        </span>
      </div>
    );
  }
  return (
    <div className="loading-line" role="status" data-testid="qw-export-status">
      Export {status.status ?? "queued"}
      {status.progress !== null && status.progress !== undefined
        ? ` · ${status.progress}%`
        : ""}
    </div>
  );
}

type BaseQuery =
  | { mode: "RAW"; sql: string }
  | { mode: "BUILDER"; definition: BuilderDefinition };

/**
 * Query report writer workspace (feature 22): visual single-view builder or
 * raw SELECT/WITH mode, bound parameter panel, results grid with truncation
 * notice, save/share controls, CSV export reusing the feature-21 job and
 * audited run history. Read-only by construction — there is no write path.
 */
export function QueryWriterPage({
  canRun,
  canSave,
  canManage,
  userId,
}: QueryWriterPageProps) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const saveTitleId = useId();
  const historyTitleId = useId();

  const schemaQuery = useQuery(querySchemaQueryOptions());
  const savedQueriesQuery = useQuery(savedQueriesQueryOptions());
  const runsQuery = useQuery(queryRunsQueryOptions());

  const schema: QuerySchemaOut | undefined = schemaQuery.data;
  const views = schema?.views ?? [];
  const limits = schema?.limits ?? FALLBACK_LIMITS;
  const configured = schema?.configured ?? false;

  const [mode, setMode] = useState<QueryMode>("BUILDER");
  const [builder, setBuilder] = useState<BuilderState>(emptyBuilderState(""));
  const [rawSql, setRawSql] = useState("");
  const [rawParams, setRawParams] = useState<Record<string, string>>({});
  const [rowLimit, setRowLimit] = useState("");
  const [loadedSaved, setLoadedSaved] = useState<SavedQueryOut | null>(null);
  const [lastRun, setLastRun] = useState<{
    payload: QueryRunCreate;
    result: QueryRunOut;
  } | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

  const [saveOpen, setSaveOpen] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [saveDescription, setSaveDescription] = useState("");
  const [saveShared, setSaveShared] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<SavedQueryOut | null>(null);
  const [historyDetail, setHistoryDetail] = useState<QueryRunHistoryOut | null>(
    null,
  );
  const [exportId, setExportId] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const effectiveBuilder: BuilderState = builder.view
    ? builder
    : emptyBuilderState(views[0]?.name ?? "");
  const placeholders = extractPlaceholders(rawSql);

  const invalidateSaved = () => {
    void queryClient.invalidateQueries({ queryKey: queryWriterKeys.saved() });
  };
  const invalidateRuns = () => {
    void queryClient.invalidateQueries({ queryKey: queryWriterKeys.runs() });
  };

  const buildBaseQuery = (): BaseQuery | string => {
    if (mode === "RAW") {
      if (!rawSql.trim()) {
        return "Enter a select or with statement.";
      }
      return { mode: "RAW", sql: rawSql };
    }
    const issue = validateBuilderState(effectiveBuilder);
    if (issue) {
      return issue;
    }
    return {
      mode: "BUILDER",
      definition: toBuilderDefinition(effectiveBuilder, null),
    };
  };

  const parseLimit = (): number | null | string => {
    if (!rowLimit.trim()) {
      return null;
    }
    const value = Number(rowLimit);
    if (!Number.isInteger(value) || value < 1) {
      return "Row limit must be a whole number of at least 1.";
    }
    if (value > limits.max_limit) {
      return `Row limit must not exceed ${limits.max_limit}.`;
    }
    return value;
  };

  const runMutation = useMutation({
    mutationFn: (payload: QueryRunCreate) => runQuery(payload),
    onSuccess: (result, payload) => {
      setRunError(null);
      setLastRun({ payload, result });
      invalidateRuns();
    },
    onError: (error) => {
      setRunError(queryErrorMessage(error, "The query could not be run."));
      setLastRun(null);
      invalidateRuns();
    },
  });

  const handleRun = () => {
    if (!canRun) {
      return;
    }
    if (!configured) {
      setRunError("The query writer is not configured.");
      return;
    }
    const base = buildBaseQuery();
    if (typeof base === "string") {
      setRunError(base);
      return;
    }
    const limit = parseLimit();
    if (typeof limit === "string") {
      setRunError(limit);
      return;
    }
    let payload: QueryRunCreate;
    if (base.mode === "RAW") {
      const params: Record<string, unknown> = {};
      for (const name of placeholders) {
        const value = rawParams[name] ?? "";
        if (value.trim() === "") {
          setRunError(`Provide a value for :${name}.`);
          return;
        }
        params[name] = value;
      }
      payload = {
        mode: "RAW",
        sql: base.sql,
        params,
        limit,
        saved_query_id: loadedSaved?.mode === "RAW" ? loadedSaved.id : null,
      };
    } else {
      payload = {
        mode: "BUILDER",
        definition: toBuilderDefinition(effectiveBuilder, limit),
        saved_query_id: loadedSaved?.mode === "BUILDER" ? loadedSaved.id : null,
      };
    }
    setRunError(null);
    runMutation.mutate(payload);
  };

  const exportMutation = useMutation({
    mutationFn: (input: QueryExportCreate) => createQueryExport(input),
    onSuccess: (created) => {
      setExportError(null);
      setExportId(created.export_id);
      showToast("Export queued in the background.");
    },
    onError: (error) =>
      setExportError(queryErrorMessage(error, "The export could not be started.")),
  });

  const handleExport = () => {
    if (!lastRun || !canRun || !configured) {
      return;
    }
    const payload = lastRun.payload;
    const input: QueryExportCreate =
      payload.mode === "RAW"
        ? { mode: "RAW", sql: payload.sql ?? "", params: payload.params ?? {} }
        : { mode: "BUILDER", definition: payload.definition ?? null };
    setExportId(null);
    setExportError(null);
    exportMutation.mutate(input);
  };

  const saveMutation = useMutation({
    mutationFn: (input: { base: BaseQuery; name: string; description: string; shared: boolean }) => {
      const description = input.description === "" ? null : input.description;
      if (
        loadedSaved &&
        loadedSaved.mode === input.base.mode &&
        loadedSaved.owner_user_id === userId
      ) {
        const update: SavedQueryUpdate = { name: input.name, description };
        if (input.base.mode === "RAW") {
          update.sql_text = input.base.sql;
        } else {
          update.definition = input.base.definition;
        }
        if (canManage) {
          update.shared = input.shared;
        }
        return updateSavedQuery(loadedSaved.id, update);
      }
      const create: SavedQueryCreate = {
        name: input.name,
        description,
        mode: input.base.mode,
        shared: canManage && input.shared,
      };
      if (input.base.mode === "RAW") {
        create.sql_text = input.base.sql;
      } else {
        create.definition = input.base.definition;
      }
      return createSavedQuery(create);
    },
    onSuccess: (saved) => {
      setLoadedSaved(saved);
      setSaveOpen(false);
      showToast("Query saved.");
      invalidateSaved();
    },
    onError: (error) =>
      setSaveError(queryErrorMessage(error, "The query could not be saved.")),
  });

  const openSave = () => {
    setSaveName(loadedSaved?.name ?? "");
    setSaveDescription(loadedSaved?.description ?? "");
    setSaveShared(loadedSaved?.shared ?? false);
    setSaveError(null);
    setSaveOpen(true);
  };

  const submitSave = () => {
    const name = saveName.trim();
    if (!name) {
      setSaveError("Name is required.");
      return;
    }
    const base = buildBaseQuery();
    if (typeof base === "string") {
      setSaveError(base);
      return;
    }
    setSaveError(null);
    saveMutation.mutate({
      base,
      name,
      description: saveDescription.trim(),
      shared: saveShared,
    });
  };

  const shareMutation = useMutation({
    mutationFn: (input: { id: string; shared: boolean }) =>
      shareSavedQuery(input.id, input.shared),
    onSuccess: (saved) => {
      if (loadedSaved?.id === saved.id) {
        setLoadedSaved(saved);
      }
      showToast(saved.shared ? "Query shared." : "Query no longer shared.");
      invalidateSaved();
    },
    onError: (error) =>
      showToast(queryErrorMessage(error, "The share setting could not be changed.")),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteSavedQuery(id),
    onSuccess: (_result, id) => {
      if (loadedSaved?.id === id) {
        setLoadedSaved(null);
      }
      setDeleteTarget(null);
      showToast("Query deleted.");
      invalidateSaved();
    },
    onError: (error) => {
      setDeleteTarget(null);
      showToast(queryErrorMessage(error, "The query could not be deleted."));
    },
  });

  const loadSaved = (saved: SavedQueryOut) => {
    setLoadedSaved(saved);
    setMode(saved.mode);
    setRunError(null);
    if (saved.mode === "RAW") {
      setRawSql(saved.sql_text ?? "");
      setRawParams({});
    } else {
      setBuilder(
        fromBuilderDefinition(saved.definition, views, views[0]?.name ?? ""),
      );
    }
    showToast(`Loaded ${saved.name}.`);
  };

  const savedQueries = savedQueriesQuery.data ?? [];
  const runs = runsQuery.data ?? [];

  const savedColumns: DataTableColumn<SavedQueryOut>[] = [
    {
      key: "name",
      header: "Name",
      render: (row) => (
        <span>
          {row.name}
          <span className="cell-sub">
            {row.owner_user_id === userId ? "Yours" : "Shared by another user"}
            {row.description ? ` · ${row.description}` : ""}
          </span>
        </span>
      ),
    },
    {
      key: "mode",
      header: "Mode",
      render: (row) => sentenceCase(row.mode),
    },
    {
      key: "shared",
      header: "Visibility",
      render: (row) => (
        <StatusPill tone={row.shared ? "default" : "muted"}>
          {row.shared ? "Shared" : "Private"}
        </StatusPill>
      ),
    },
    {
      key: "updated",
      header: "Updated",
      render: (row) => formatTimestamp(row.updated_at),
    },
    {
      key: "actions",
      header: "Action",
      render: (row) => {
        const isOwner = row.owner_user_id === userId;
        if (!canManage && !(isOwner && canSave)) {
          return <span className="cell-sub">Click row to load</span>;
        }
        return (
          <span className="row-actions">
            {canManage ? (
              <button
                type="button"
                className="row-action"
                data-testid={`qw-saved-share-${row.id}`}
                disabled={shareMutation.isPending}
                onClick={() =>
                  shareMutation.mutate({ id: row.id, shared: !row.shared })
                }
              >
                {row.shared ? "Unshare" : "Share"}
              </button>
            ) : null}
            {isOwner && canSave ? (
              <button
                type="button"
                className="row-action"
                data-testid={`qw-saved-delete-${row.id}`}
                onClick={() => setDeleteTarget(row)}
              >
                Delete
              </button>
            ) : null}
          </span>
        );
      },
    },
  ];

  const runColumns: DataTableColumn<QueryRunHistoryOut>[] = [
    {
      key: "when",
      header: "When",
      render: (row) => formatTimestamp(row.created_at),
    },
    {
      key: "mode",
      header: "Mode",
      render: (row) => sentenceCase(row.mode),
    },
    {
      key: "outcome",
      header: "Outcome",
      render: (row) => (
        <StatusPill tone={outcomeTone(row.outcome)}>{sentenceCase(row.outcome)}</StatusPill>
      ),
    },
    {
      key: "rows",
      header: "Rows",
      numeric: true,
      render: (row) => `${row.row_count}${row.truncated ? "+" : ""}`,
    },
    {
      key: "duration",
      header: "Ms",
      numeric: true,
      render: (row) => String(row.duration_ms),
    },
    {
      key: "statement",
      header: "Statement",
      render: (row) => (
        <span
          className="qw-statement-cell"
          title={row.statement_text}
          data-testid={`qw-run-statement-${row.id}`}
        >
          {row.statement_text.replace(/\s+/g, " ").slice(0, 70)}
        </span>
      ),
    },
  ];

  const updatingLoaded =
    loadedSaved !== null &&
    loadedSaved.mode === mode &&
    loadedSaved.owner_user_id === userId;

  return (
    <>
      <PageHeader
        title="Query writer"
        subtitle="Ad-hoc reports over pre-joined reporting cubes · Read-only"
        breadcrumbs={[{ label: "Query writer" }]}
        actions={
          <>
            {canSave ? (
              <Button data-testid="qw-save-button" onClick={openSave}>
                {updatingLoaded ? "Update query" : "Save query"}
              </Button>
            ) : null}
            {canRun ? (
              <Button
                variant="primary"
                data-testid="qw-run-button"
                disabled={
                  runMutation.isPending || schemaQuery.isLoading || !configured
                }
                onClick={handleRun}
              >
                {runMutation.isPending ? "Running…" : "Run"}
              </Button>
            ) : null}
          </>
        }
      />

      {schemaQuery.isError ? (
        <div className="error-state" role="alert" data-testid="qw-schema-error">
          {" "}
          {queryErrorMessage(
            schemaQuery.error,
            "The reporting cube schema could not be loaded.",
          )}
        </div>
      ) : null}
      {!schemaQuery.isLoading && schemaQuery.data && !configured ? (
        <div
          className="error-state"
          role="alert"
          data-testid="qw-not-configured"
        >
          The query writer is not configured — the read-only reporting
          database login is missing. The rest of the system is unaffected.
        </div>
      ) : null}
      {!canRun ? (
        <div className="bulk-bar" data-testid="qw-readonly-banner">
          <span>
            Read only · reports:query:run required to run queries
          </span>
        </div>
      ) : null}

      <div className="editor-layout">
        <div className="qw-main">
          <Panel aria-labelledby="qw-query-title">
            <PanelHead
              title="Query"
              id="qw-query-title"
              meta={mode === "BUILDER" ? "Builder · One cube" : "Raw · One statement"}
              actions={
                <SegmentedControl
                  label="Query mode"
                  options={[
                    { value: "BUILDER", label: "Builder" },
                    { value: "RAW", label: "Raw SQL" },
                  ]}
                  value={mode}
                  onChange={(value) => setMode(value as QueryMode)}
                />
              }
            />
            <PanelBody>
              {loadedSaved ? (
                <div className="bulk-bar" data-testid="qw-loaded-query">
                  <span>
                    Loaded saved query · <strong>{loadedSaved.name}</strong>
                    {loadedSaved.owner_user_id === userId ? "" : " · Shared"}
                  </span>
                  <span className="bulk-actions">
                    <Button
                      size="sm"
                      variant="text"
                      data-testid="qw-clear-loaded"
                      onClick={() => setLoadedSaved(null)}
                    >
                      New query
                    </Button>
                  </span>
                </div>
              ) : null}
              {schemaQuery.isLoading ? (
                <div className="loading-line" role="status">
                  Loading reporting cube schema
                </div>
              ) : mode === "BUILDER" ? (
                <BuilderPanel
                  views={views}
                  value={effectiveBuilder}
                  onChange={setBuilder}
                />
              ) : (
                <>
                  <SqlEditor
                    value={rawSql}
                    onChange={setRawSql}
                    ariaLabel="Raw SQL query"
                  />
                  {placeholders.length > 0 ? (
                    <div
                      className="form-grid qw-params"
                      data-testid="qw-params-panel"
                    >
                      {placeholders.map((name) => (
                        <Field
                          key={name}
                          label={`:${name}`}
                          htmlFor={`qw-param-${name}`}
                          hint="Bound parameter value"
                        >
                          <Input
                            id={`qw-param-${name}`}
                            data-testid={`qw-param-${name}`}
                            value={rawParams[name] ?? ""}
                            onChange={(event) =>
                              setRawParams((previous) => ({
                                ...previous,
                                [name]: event.target.value,
                              }))
                            }
                          />
                        </Field>
                      ))}
                    </div>
                  ) : null}
                </>
              )}
              <div className="form-grid qw-limit-row">
                <Field
                  label="Row limit"
                  htmlFor="qw-row-limit"
                  hint={`Optional · Default ${limits.default_limit} · Max ${limits.max_limit} · Timeout ${Math.round(limits.timeout_ms / 1000)}S`}
                >
                  <Input
                    id="qw-row-limit"
                    data-testid="qw-row-limit"
                    inputMode="numeric"
                    placeholder={String(limits.default_limit)}
                    value={rowLimit}
                    onChange={(event) => setRowLimit(event.target.value)}
                  />
                </Field>
              </div>
            </PanelBody>
          </Panel>

          <Panel aria-labelledby="qw-results-title">
            <PanelHead
              title="Results"
              id="qw-results-title"
              meta={
                lastRun
                  ? `${lastRun.result.row_count} rows · ${lastRun.result.duration_ms} ms`
                  : "No run yet"
              }
              actions={
                lastRun && canRun ? (
                  <Button
                    size="sm"
                    data-testid="qw-export-button"
                    disabled={!configured || exportMutation.isPending}
                    onClick={handleExport}
                  >
                    {exportMutation.isPending
                      ? "Exporting…"
                      : "Export CSV"}
                  </Button>
                ) : undefined
              }
            />
            <PanelBody>
              {exportError ? (
                <div
                  className="error-state"
                  role="alert"
                  data-testid="qw-export-error"
                >
                  {exportError}
                </div>
              ) : null}
              {exportId ? <QueryExportStatus exportId={exportId} /> : null}
              {runError ? (
                <div
                  className="error-state"
                  role="alert"
                  data-testid="qw-run-error"
                >
                  {runError}
                </div>
              ) : null}
              {lastRun ? (
                <>
                  {lastRun.result.truncated ? (
                    <div
                      className="bulk-bar qw-truncated"
                      role="status"
                      data-testid="qw-truncation-notice"
                    >
                      <span className="bulk-count">
                        Truncated — only the first{" "}
                        {lastRun.result.row_count} rows are shown (row cap hit)
                      </span>
                      <span>
                        Narrow the query or export CSV for the full result.
                      </span>
                    </div>
                  ) : null}
                  <ResultsGrid
                    key={lastRun.result.run_id}
                    result={lastRun.result}
                  />
                </>
              ) : (
                <div className="empty-state" data-testid="qw-no-results">
                  <strong>No results yet</strong>
                  Build or write a query, then run it.
                </div>
              )}
            </PanelBody>
          </Panel>
        </div>

        <aside className="rail" aria-label="Reporting cubes">
          <Panel aria-labelledby="qw-schema-title">
            <PanelHead
              title="Reporting cubes"
              id="qw-schema-title"
              meta={`${views.length} cubes · Read only`}
            />
            <PanelBody>
              {views.length === 0 && !schemaQuery.isLoading ? (
                <span className="cell-sub">No reporting cubes available.</span>
              ) : null}
              {views.map((view, index) => {
                const cube = viewCubeFor(view.name);
                const businessColumns = view.columns.filter(
                  (column) => !column.is_key,
                );
                const idColumns = view.columns.filter(
                  (column) => column.is_key,
                );
                return (
                  <details
                    className="qw-schema-view"
                    key={view.name}
                    open={index === 0}
                    data-testid={`qw-schema-view-${view.name}`}
                  >
                    <summary>
                      <span className="qw-schema-title">{cube.title}</span>
                      <span className="cell-sub">{cube.grain}</span>
                    </summary>
                    <div className="qw-schema-meta">
                      <span className="qw-schema-raw">{view.name}</span>
                      <span className="qw-schema-desc">{cube.description}</span>
                    </div>
                    <ul className="qw-schema-cols">
                      {businessColumns.map((column) => (
                        <li key={column.name}>
                          <span>{column.name}</span>
                          <span className="qw-col-type">
                            {column.category}
                            {column.category === "jsonb"
                              ? " · Not in builder"
                              : ""}
                          </span>
                        </li>
                      ))}
                      {idColumns.length > 0 ? (
                        <li
                          className="qw-schema-group"
                          data-testid={`qw-schema-id-group-${view.name}`}
                        >
                          ID columns · Raw join only
                        </li>
                      ) : null}
                      {idColumns.map((column) => (
                        <li key={column.name}>
                          <span>{column.name}</span>
                          <span className="qw-col-type">
                            {column.category} · ID
                            {column.category === "jsonb"
                              ? " · Not in builder"
                              : ""}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </details>
                );
              })}
            </PanelBody>
          </Panel>
        </aside>
      </div>

      <Panel aria-labelledby="qw-saved-title">
        <PanelHead
          title="Saved queries"
          id="qw-saved-title"
          meta={`${savedQueries.length} saved · Click to load`}
        />
        <DataTable
          columns={savedColumns}
          rows={savedQueries}
          getRowKey={(row) => row.id}
          onRowClick={loadSaved}
          caption="Saved queries visible to you: your own plus queries shared by others. Click a row to load it."
          emptyTitle="No saved queries"
          emptyMessage="Save a query to reuse it later. Saved queries are private until shared."
        />
        {savedQueriesQuery.isError ? (
          <PanelBody>
            <div className="error-state" role="alert">
              {" "}
              {queryErrorMessage(
                savedQueriesQuery.error,
                "Saved queries could not be loaded.",
              )}
            </div>
          </PanelBody>
        ) : null}
      </Panel>

      <Panel aria-labelledby="qw-history-title">
        <PanelHead
          title="Run history"
          id="qw-history-title"
          meta={`${runs.length} runs · Click for detail`}
        />
        <DataTable
          columns={runColumns}
          rows={runs}
          getRowKey={(row) => row.id}
          onRowClick={setHistoryDetail}
          caption="Audited query run history: actor scope applies (your runs, or every run with reports:query:manage)."
          emptyTitle="No runs yet"
          emptyMessage="Every run — including blocked and timed-out ones — is recorded here."
        />
        <div className="panel-body">
          <span className="cell-sub">
            Click a row for the full statement and parameters · Every run is
            audited · Result rows are never stored.
          </span>
        </div>
        {runsQuery.isError ? (
          <PanelBody>
            <div className="error-state" role="alert">
              {" "}
              {queryErrorMessage(
                runsQuery.error,
                "Run history could not be loaded.",
              )}
            </div>
          </PanelBody>
        ) : null}
      </Panel>

      <Dialog
        open={saveOpen}
        onClose={() => {
          if (!saveMutation.isPending) {
            setSaveOpen(false);
          }
        }}
        aria-labelledby={saveTitleId}
        className="confirm-dialog"
      >
        <div className="dialog-head">
          <div className="dialog-head-main">
            <span className="dialog-eyebrow">
              {mode === "BUILDER" ? "Saved builder query" : "Saved raw query"}
            </span>
            <h2 id={saveTitleId} className="dialog-title">
              {updatingLoaded ? "Update saved query" : "Save query"}
            </h2>
          </div>
          <IconButton
            label="Close save dialog"
            size="sm"
            onClick={() => {
              if (!saveMutation.isPending) {
                setSaveOpen(false);
              }
            }}
          >
            <X aria-hidden="true" />
          </IconButton>
        </div>
        <div className="dialog-body">
          {saveError ? (
            <div
              className="error-state"
              role="alert"
              data-testid="qw-save-error"
            >
              {saveError}
            </div>
          ) : null}
          <div className="field">
            <label htmlFor="qw-save-name">Name *</label>
            <Input
              id="qw-save-name"
              data-testid="qw-save-name"
              value={saveName}
              disabled={saveMutation.isPending}
              onChange={(event) => setSaveName(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="qw-save-description">Description</label>
            <Textarea
              id="qw-save-description"
              data-testid="qw-save-description"
              value={saveDescription}
              disabled={saveMutation.isPending}
              onChange={(event) => setSaveDescription(event.target.value)}
            />
          </div>
          {canManage ? (
            <div className="field">
              <label htmlFor="qw-save-shared">Share with other reporters</label>
              <label className="check-control" htmlFor="qw-save-shared">
                <input
                  id="qw-save-shared"
                  data-testid="qw-save-shared"
                  type="checkbox"
                  checked={saveShared}
                  disabled={saveMutation.isPending}
                  onChange={(event) => setSaveShared(event.target.checked)}
                />
                <span>{saveShared ? "Shared" : "Private"}</span>
              </label>
            </div>
          ) : (
            <p className="field-hint">
              Saved queries are private. Sharing requires reports:query:manage.
            </p>
          )}
          {updatingLoaded ? (
            <p className="field-hint">
              Saving updates the loaded query “{loadedSaved?.name}”.
            </p>
          ) : (
            <p className="field-hint">Saving creates a new saved query.</p>
          )}
        </div>
        <div className="dialog-foot">
          <Button
            onClick={() => setSaveOpen(false)}
            disabled={saveMutation.isPending}
          >
            Cancel
          </Button>
          <Button
            variant="primary"
            data-testid="qw-save-submit"
            disabled={saveMutation.isPending}
            onClick={submitSave}
          >
            {saveMutation.isPending ? "Saving…" : "Save query"}
          </Button>
        </div>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete saved query"
        description={
          deleteTarget
            ? `Delete “${deleteTarget.name}”. Run history stays; this cannot be undone.`
            : ""
        }
        confirmLabel="Delete"
        busyLabel="Deleting…"
        busy={deleteMutation.isPending}
        onConfirm={() => {
          if (deleteTarget) {
            deleteMutation.mutate(deleteTarget.id);
          }
        }}
        onClose={() => {
          if (!deleteMutation.isPending) {
            setDeleteTarget(null);
          }
        }}
      />

      <Dialog
        open={historyDetail !== null}
        onClose={() => setHistoryDetail(null)}
        aria-labelledby={historyTitleId}
        className="confirm-dialog"
      >
        <div className="dialog-head">
          <div className="dialog-head-main">
            <span className="dialog-eyebrow">Run history</span>
            <h2 id={historyTitleId} className="dialog-title">
              {historyDetail?.outcome ?? "Run"}{" "}
              {historyDetail?.mode ? `· ${historyDetail.mode}` : ""}
            </h2>
          </div>
          <IconButton
            label="Close run detail"
            size="sm"
            onClick={() => setHistoryDetail(null)}
          >
            <X aria-hidden="true" />
          </IconButton>
        </div>
        {historyDetail ? (
          <div className="dialog-body">
            <p className="field-hint">
              {formatTimestamp(historyDetail.created_at)} ·{" "}
              {historyDetail.row_count}
              {historyDetail.truncated ? "+" : ""} rows ·{" "}
              {historyDetail.duration_ms} ms
            </p>
            {historyDetail.error_code ? (
              <div className="error-state" role="alert">
                {historyDetail.error_code}
                {historyDetail.error_message
                  ? ` — ${historyDetail.error_message}`
                  : ""}
              </div>
            ) : null}
            <pre className="qw-statement" data-testid="qw-history-statement">
              {historyDetail.statement_text}
            </pre>
            <pre className="qw-statement" data-testid="qw-history-params">
              {JSON.stringify(historyDetail.params, null, 2)}
            </pre>
          </div>
        ) : null}
        <div className="dialog-foot">
          <Button onClick={() => setHistoryDetail(null)}>Close</Button>
        </div>
      </Dialog>
    </>
  );
}
