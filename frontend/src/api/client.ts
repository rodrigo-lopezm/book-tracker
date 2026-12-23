import { resolveApiBaseUrl } from "../config";
import type {
  AnalyticsAdvancedResponse,
  AnalyticsOverviewResponse,
  AnalyticsQueryParams,
  AnnualGoalProgressResponse,
  AuthMeResponse,
  AuthUserResponse,
  BookLookupResponse,
  BookQuoteResponse,
  BookQuotesListResponse,
  BookResponse,
  ChangePasswordRequest,
  CommunitySuggestionsResponse,
  CreateBookQuoteRequest,
  CreateReadingSessionRequest,
  CreateShelfRequest,
  CsvEnrichRequest,
  CsvEnrichResponse,
  CsvImportPreviewResponse,
  CsvImportRequest,
  CsvImportResponse,
  DeleteAccountRequest,
  HealthResponse,
  JsonBackupPreviewResponse,
  JsonBackupRestoreRequest,
  JsonBackupRestoreResponse,
  LinkEditionWorkRequest,
  ListBooksParams,
  ListWorksParams,
  LocalLoginRequest,
  LocalRegisterRequest,
  MergeWorksRequest,
  OAuthLinkStartResponse,
  OAuthProvider,
  PaginatedResponse,
  PaginationParams,
  PatchBookEditionRequest,
  PatchShelfRequest,
  PatchUserBookRequest,
  PatchUserProfileRequest,
  ReadingSessionCreateResponse,
  ReadingSessionsListResponse,
  ReadingGoalsListResponse,
  SetUserBookShelvesRequest,
  ShelfResponse,
  ShelvesListResponse,
  TrackBookRequest,
  UpdateUserBookRequest,
  UpdateApplyResponse,
  UpdateStatusResponse,
  UpsertReadingGoalRequest,
  UserBookResponse,
  UserDataExportResponse,
  WorkRankingResponse,
  WorkResponse,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly url: string;

  constructor(status: number, detail: string, url: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.url = url;
  }
}

export interface ApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function buildQueryString(
  params: Record<string, string | number | boolean | undefined>,
): string {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined) {
      continue;
    }
    const serialized = String(value).trim();
    if (serialized.length > 0) {
      searchParams.set(key, serialized);
    }
  }
  const query = searchParams.toString();
  return query ? `?${query}` : "";
}

async function extractErrorDetail(response: Response): Promise<string> {
  const fallback = response.statusText || `HTTP ${response.status}`;
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.toLowerCase().includes("application/json")) {
    return fallback;
  }

  try {
    const body = (await response.json()) as {
      detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
    };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail.trim();
    }
    if (Array.isArray(body.detail) && body.detail.length > 0) {
      const messages = body.detail
        .map((item) => item.msg?.trim())
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
  } catch {
    return fallback;
  }

  return fallback;
}

export class BookTrackerApiClient {
  readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly unauthorizedListeners = new Set<() => void>();

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = resolveApiBaseUrl(options.baseUrl);
    this.fetchImpl = options.fetchImpl ?? ((...args) => globalThis.fetch(...args));
  }

  subscribeUnauthorized(listener: () => void): () => void {
    this.unauthorizedListeners.add(listener);
    return () => {
      this.unauthorizedListeners.delete(listener);
    };
  }

  private notifyUnauthorized(): void {
    for (const listener of this.unauthorizedListeners) {
      listener();
    }
  }

  private async requestWithStatus<T>(
    path: string,
    init: RequestInit = {},
    expectNoContent = false,
  ): Promise<{ data: T; status: number }> {
    const url = `${this.baseUrl}${path}`;
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    if (init.body !== undefined && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const response = await this.fetchImpl(url, {
      ...init,
      credentials: init.credentials ?? "include",
      headers,
    });

    if (!response.ok) {
      const detail = await extractErrorDetail(response);
      if (response.status === 401 && path !== "/api/auth/me") {
        this.notifyUnauthorized();
      }
      throw new ApiError(response.status, detail, url);
    }

    if (expectNoContent || response.status === 204) {
      return { data: undefined as T, status: response.status };
    }

    return { data: (await response.json()) as T, status: response.status };
  }

  private async request<T>(
    path: string,
    init: RequestInit = {},
    expectNoContent = false,
  ): Promise<T> {
    const { data } = await this.requestWithStatus<T>(path, init, expectNoContent);
    return data;
  }

  getHealth(signal?: AbortSignal): Promise<HealthResponse> {
    return this.request<HealthResponse>("/health", { method: "GET", signal });
  }

  getAuthMe(signal?: AbortSignal): Promise<AuthMeResponse> {
    return this.request<AuthMeResponse>("/api/auth/me", { method: "GET", signal });
  }

  registerLocal(
    payload: LocalRegisterRequest,
    signal?: AbortSignal,
  ): Promise<AuthUserResponse> {
    return this.request<AuthUserResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  loginLocal(payload: LocalLoginRequest, signal?: AbortSignal): Promise<AuthUserResponse> {
    return this.request<AuthUserResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  changePassword(
    payload: ChangePasswordRequest,
    signal?: AbortSignal,
  ): Promise<AuthUserResponse> {
    return this.request<AuthUserResponse>("/api/auth/me/password", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  updateProfile(
    payload: PatchUserProfileRequest,
    signal?: AbortSignal,
  ): Promise<AuthUserResponse> {
    return this.request<AuthUserResponse>("/api/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    });
  }

  exportMyData(signal?: AbortSignal): Promise<UserDataExportResponse> {
    return this.request<UserDataExportResponse>("/api/auth/me/export", {
      method: "GET",
      signal,
    });
  }

  deleteMyAccount(payload: DeleteAccountRequest, signal?: AbortSignal): Promise<void> {
    return this.request<void>(
      "/api/auth/me",
      {
        method: "DELETE",
        body: JSON.stringify(payload),
        signal,
      },
      true,
    );
  }

  logout(signal?: AbortSignal): Promise<void> {
    return this.request<void>("/api/auth/logout", { method: "POST", signal }, true);
  }

  logoutAll(signal?: AbortSignal): Promise<void> {
    return this.request<void>("/api/auth/logout-all", { method: "POST", signal }, true);
  }

  startOAuthLink(
    provider: OAuthProvider,
    nextPath = "/",
    signal?: AbortSignal,
  ): Promise<OAuthLinkStartResponse> {
    const query = buildQueryString({ next: nextPath });
    return this.request<OAuthLinkStartResponse>(
      `/api/auth/${encodeURIComponent(provider)}/link${query}`,
      { method: "POST", signal },
    );
  }

  unlinkOAuthProvider(provider: OAuthProvider, signal?: AbortSignal): Promise<AuthUserResponse> {
    return this.request<AuthUserResponse>(
      `/api/auth/providers/${encodeURIComponent(provider)}`,
      { method: "DELETE", signal },
    );
  }

  getOAuthUrl(provider: OAuthProvider, mode: "login", nextPath = "/"): string {
    const query = buildQueryString({ next: nextPath });
    return `${this.baseUrl}/api/auth/${encodeURIComponent(provider)}/${mode}${query}`;
  }

  listBooks(
    params: ListBooksParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<UserBookResponse>> {
    const query = buildQueryString({
      q: params.q,
      title: params.title,
      author: params.author,
      genre: params.genre,
      status: params.status,
      min_rating: params.min_rating,
      language: params.language,
      literary_form: params.literary_form,
      format: params.format,
      shelf: params.shelf,
      lent: params.lent,
      sort_by: params.sort_by,
      sort_dir: params.sort_dir,
      limit: params.limit,
      offset: params.offset,
    });
    return this.request<PaginatedResponse<UserBookResponse>>(`/api/books${query}`, {
      method: "GET",
      signal,
    });
  }

  lookupBook(isbn: string, signal?: AbortSignal): Promise<BookLookupResponse> {
    return this.request<BookLookupResponse>(`/api/books/lookup/${encodeURIComponent(isbn)}`, {
      method: "GET",
      signal,
    });
  }

  getBook(isbn: string, signal?: AbortSignal): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/${encodeURIComponent(isbn)}`, {
      method: "GET",
      signal,
    });
  }

  getBookRecord(recordId: number, signal?: AbortSignal): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}`, {
      method: "GET",
      signal,
    });
  }

  async trackBookWithMeta(
    payload: TrackBookRequest,
    signal?: AbortSignal,
  ): Promise<{ record: UserBookResponse; created: boolean }> {
    const { data, status } = await this.requestWithStatus<UserBookResponse>("/api/books", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
    return { record: data, created: status === 201 };
  }

  async trackBook(payload: TrackBookRequest, signal?: AbortSignal): Promise<UserBookResponse> {
    const { record } = await this.trackBookWithMeta(payload, signal);
    return record;
  }

  updateBook(
    isbn: string,
    payload: UpdateUserBookRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/${encodeURIComponent(isbn)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
      signal,
    });
  }

  updateBookRecord(
    recordId: number,
    payload: UpdateUserBookRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
      signal,
    });
  }

  patchBook(
    isbn: string,
    payload: PatchUserBookRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/${encodeURIComponent(isbn)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    });
  }

  patchBookRecord(
    recordId: number,
    payload: PatchUserBookRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    });
  }

  patchBookEditionRecord(
    recordId: number,
    payload: PatchBookEditionRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}/edition`, {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    });
  }

  resetBookEditionOverride(recordId: number, signal?: AbortSignal): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}/edition-override`, {
      method: "DELETE",
      signal,
    });
  }

  getBookCommunitySuggestions(
    recordId: number,
    signal?: AbortSignal,
  ): Promise<CommunitySuggestionsResponse> {
    return this.request<CommunitySuggestionsResponse>(
      `/api/books/records/${recordId}/community-suggestions`,
      {
        method: "GET",
        signal,
      },
    );
  }

  deleteBook(isbn: string, signal?: AbortSignal): Promise<void> {
    return this.request<void>(
      `/api/books/${encodeURIComponent(isbn)}`,
      { method: "DELETE", signal },
      true,
    );
  }

  deleteBookRecord(recordId: number, signal?: AbortSignal): Promise<void> {
    return this.request<void>(
      `/api/books/records/${recordId}`,
      { method: "DELETE", signal },
      true,
    );
  }

  previewCsvImport(csvText: string, signal?: AbortSignal): Promise<CsvImportPreviewResponse> {
    return this.request<CsvImportPreviewResponse>("/api/books/import/csv/preview", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText }),
      signal,
    });
  }

  importCsv(payload: CsvImportRequest, signal?: AbortSignal): Promise<CsvImportResponse> {
    return this.request<CsvImportResponse>("/api/books/import/csv", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  enrichCsvRecords(payload: CsvEnrichRequest, signal?: AbortSignal): Promise<CsvEnrichResponse> {
    return this.request<CsvEnrichResponse>("/api/books/import/csv/enrich", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  async exportBooksCsv(signal?: AbortSignal): Promise<string> {
    const url = `${this.baseUrl}/api/books/export/csv`;
    const headers = new Headers();
    headers.set("Accept", "text/csv, application/json");

    const response = await this.fetchImpl(url, {
      method: "GET",
      credentials: "include",
      headers,
      signal,
    });

    if (!response.ok) {
      const detail = await extractErrorDetail(response);
      if (response.status === 401) {
        this.notifyUnauthorized();
      }
      throw new ApiError(response.status, detail, url);
    }

    return response.text();
  }

  previewJsonBackup(
    jsonText: string,
    signal?: AbortSignal,
  ): Promise<JsonBackupPreviewResponse> {
    return this.request<JsonBackupPreviewResponse>("/api/books/import/json/preview", {
      method: "POST",
      body: JSON.stringify({ json_text: jsonText }),
      signal,
    });
  }

  restoreJsonBackup(
    payload: JsonBackupRestoreRequest,
    signal?: AbortSignal,
  ): Promise<JsonBackupRestoreResponse> {
    return this.request<JsonBackupRestoreResponse>("/api/books/import/json", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  listReadingSessions(
    recordId: number,
    signal?: AbortSignal,
  ): Promise<ReadingSessionsListResponse> {
    return this.request<ReadingSessionsListResponse>(`/api/books/records/${recordId}/sessions`, {
      method: "GET",
      signal,
    });
  }

  createReadingSession(
    recordId: number,
    payload: CreateReadingSessionRequest,
    signal?: AbortSignal,
  ): Promise<ReadingSessionCreateResponse> {
    return this.request<ReadingSessionCreateResponse>(`/api/books/records/${recordId}/sessions`, {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  deleteReadingSession(
    recordId: number,
    sessionId: number,
    signal?: AbortSignal,
  ): Promise<void> {
    return this.request<void>(
      `/api/books/records/${recordId}/sessions/${sessionId}`,
      { method: "DELETE", signal },
      true,
    );
  }

  listShelves(signal?: AbortSignal): Promise<ShelvesListResponse> {
    return this.request<ShelvesListResponse>("/api/shelves", { method: "GET", signal });
  }

  createShelf(payload: CreateShelfRequest, signal?: AbortSignal): Promise<ShelfResponse> {
    return this.request<ShelfResponse>("/api/shelves", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  updateShelf(
    shelfId: number,
    payload: PatchShelfRequest,
    signal?: AbortSignal,
  ): Promise<ShelfResponse> {
    return this.request<ShelfResponse>(`/api/shelves/${shelfId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    });
  }

  deleteShelf(shelfId: number, signal?: AbortSignal): Promise<void> {
    return this.request<void>(`/api/shelves/${shelfId}`, { method: "DELETE", signal }, true);
  }

  setBookShelves(
    recordId: number,
    payload: SetUserBookShelvesRequest,
    signal?: AbortSignal,
  ): Promise<UserBookResponse> {
    return this.request<UserBookResponse>(`/api/books/records/${recordId}/shelves`, {
      method: "PUT",
      body: JSON.stringify(payload),
      signal,
    });
  }

  listBookQuotes(recordId: number, signal?: AbortSignal): Promise<BookQuotesListResponse> {
    return this.request<BookQuotesListResponse>(`/api/books/records/${recordId}/quotes`, {
      method: "GET",
      signal,
    });
  }

  createBookQuote(
    recordId: number,
    payload: CreateBookQuoteRequest,
    signal?: AbortSignal,
  ): Promise<BookQuoteResponse> {
    return this.request<BookQuoteResponse>(`/api/books/records/${recordId}/quotes`, {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  deleteBookQuote(recordId: number, quoteId: number, signal?: AbortSignal): Promise<void> {
    return this.request<void>(
      `/api/books/records/${recordId}/quotes/${quoteId}`,
      { method: "DELETE", signal },
      true,
    );
  }

  linkEditionWork(
    isbn: string,
    payload: LinkEditionWorkRequest,
    signal?: AbortSignal,
  ): Promise<WorkResponse> {
    return this.request<WorkResponse>(`/api/books/${encodeURIComponent(isbn)}/work`, {
      method: "PUT",
      body: JSON.stringify(payload),
      signal,
    });
  }

  listWorks(
    params: ListWorksParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<WorkResponse>> {
    const query = buildQueryString({
      q: params.q,
      limit: params.limit,
      offset: params.offset,
    });
    return this.request<PaginatedResponse<WorkResponse>>(`/api/works${query}`, {
      method: "GET",
      signal,
    });
  }

  listWorkRankings(
    params: PaginationParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<WorkRankingResponse>> {
    const query = buildQueryString({
      limit: params.limit,
      offset: params.offset,
    });
    return this.request<PaginatedResponse<WorkRankingResponse>>(`/api/works/rankings${query}`, {
      method: "GET",
      signal,
    });
  }

  listWorkEditions(
    workId: number,
    signal?: AbortSignal,
    options?: { trackedOnly?: boolean },
  ): Promise<BookResponse[]> {
    const query = options?.trackedOnly ? "?tracked_only=true" : "";
    return this.request<BookResponse[]>(`/api/works/${workId}/editions${query}`, {
      method: "GET",
      signal,
    });
  }

  mergeWorks(payload: MergeWorksRequest, signal?: AbortSignal): Promise<WorkResponse> {
    return this.request<WorkResponse>("/api/works/merge", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  }

  getAnalyticsOverview(
    params: AnalyticsQueryParams = {},
    signal?: AbortSignal,
  ): Promise<AnalyticsOverviewResponse> {
    const query = buildQueryString({
      year: params.year,
      top_n: params.top_n,
    });
    return this.request<AnalyticsOverviewResponse>(`/api/analytics/overview${query}`, {
      method: "GET",
      signal,
    });
  }

  getAnalyticsAdvanced(
    params: AnalyticsQueryParams = {},
    signal?: AbortSignal,
  ): Promise<AnalyticsAdvancedResponse> {
    const query = buildQueryString({
      year: params.year,
      top_n: params.top_n,
      today: params.today,
    });
    return this.request<AnalyticsAdvancedResponse>(`/api/analytics/advanced${query}`, {
      method: "GET",
      signal,
    });
  }

  listReadingGoals(today?: string, signal?: AbortSignal): Promise<ReadingGoalsListResponse> {
    const query = buildQueryString({ today });
    return this.request<ReadingGoalsListResponse>(`/api/goals${query}`, {
      method: "GET",
      signal,
    });
  }

  getReadingGoal(
    year: number,
    today?: string,
    signal?: AbortSignal,
  ): Promise<AnnualGoalProgressResponse> {
    const query = buildQueryString({ today });
    return this.request<AnnualGoalProgressResponse>(`/api/goals/${year}${query}`, {
      method: "GET",
      signal,
    });
  }

  upsertReadingGoal(
    year: number,
    payload: UpsertReadingGoalRequest,
    today?: string,
    signal?: AbortSignal,
  ): Promise<AnnualGoalProgressResponse> {
    const query = buildQueryString({ today });
    return this.request<AnnualGoalProgressResponse>(`/api/goals/${year}${query}`, {
      method: "PUT",
      body: JSON.stringify(payload),
      signal,
    });
  }

  deleteReadingGoal(year: number, signal?: AbortSignal): Promise<void> {
    return this.request<void>(`/api/goals/${year}`, { method: "DELETE", signal }, true);
  }

  getUpdateStatus(signal?: AbortSignal): Promise<UpdateStatusResponse> {
    return this.request<UpdateStatusResponse>("/api/system/updates", {
      method: "GET",
      signal,
    });
  }

  checkForUpdates(signal?: AbortSignal): Promise<UpdateStatusResponse> {
    return this.request<UpdateStatusResponse>("/api/system/updates/check", {
      method: "POST",
      signal,
    });
  }

  triggerServerUpdate(signal?: AbortSignal): Promise<UpdateApplyResponse> {
    return this.request<UpdateApplyResponse>("/api/system/updates/apply", {
      method: "POST",
      signal,
    });
  }
}

export const apiClient = new BookTrackerApiClient();
