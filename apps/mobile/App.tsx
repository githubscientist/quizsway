import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Crypto from "expo-crypto";
import { StatusBar } from "expo-status-bar";
import { getApp, getApps, initializeApp } from "firebase/app";
import {
  connectAuthEmulator,
  createUserWithEmailAndPassword,
  getAuth,
  // @ts-expect-error This is exported by Firebase's React Native entry, not its shared type entry.
  getReactNativePersistence,
  initializeAuth,
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut,
  type Auth,
  type User,
} from "firebase/auth";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  SafeAreaView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import type { ApiPaths } from "@social-quiz/api-client";

type FeedResponse =
  ApiPaths["/v1/feed"]["get"]["responses"][200]["content"]["application/json"];
type FeedItem = FeedResponse["items"][number];
type Attempt = NonNullable<FeedItem["attempt"]>;
type LikeResponse =
  ApiPaths["/v1/quizzes/{quiz_id}/like"]["put"]["responses"][200]["content"]["application/json"];
type BookmarkResponse =
  ApiPaths["/v1/quizzes/{quiz_id}/bookmark"]["put"]["responses"][200]["content"]["application/json"];

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL?.replace(/\/+$/, "");
const FIREBASE_CONFIG = {
  apiKey: process.env.EXPO_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.EXPO_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.EXPO_PUBLIC_FIREBASE_PROJECT_ID,
  storageBucket: process.env.EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: process.env.EXPO_PUBLIC_FIREBASE_MESSAGING_SENDER_ID,
  appId: process.env.EXPO_PUBLIC_FIREBASE_APP_ID,
  measurementId: process.env.EXPO_PUBLIC_FIREBASE_MEASUREMENT_ID,
};

function firebaseAuth(): { auth: Auth | null; error: string } {
  if (!FIREBASE_CONFIG.apiKey || !FIREBASE_CONFIG.projectId || !FIREBASE_CONFIG.appId) {
    return {
      auth: null,
      error: "Set the EXPO_PUBLIC_FIREBASE_* settings and restart Expo.",
    };
  }
  const app = getApps().length ? getApp() : initializeApp(FIREBASE_CONFIG);
  try {
    let auth: Auth;
    try {
      auth = initializeAuth(app, {
        persistence: getReactNativePersistence(AsyncStorage),
      });
    } catch (caught) {
      if (!(caught instanceof Error) || !caught.message.includes("already-initialized")) {
        throw caught;
      }
      auth = getAuth(app);
    }
    const emulatorHost = process.env.EXPO_PUBLIC_FIREBASE_AUTH_EMULATOR_HOST;
    if (emulatorHost) connectAuthEmulator(auth, `http://${emulatorHost}:9099`);
    return { auth, error: "" };
  } catch (caught) {
    return {
      auth: null,
      error: caught instanceof Error ? caught.message : "Could not initialize Firebase.",
    };
  }
}

async function fetchFeedPage(
  user: User | null,
  cursor?: string,
): Promise<FeedResponse> {
  if (!API_BASE_URL) {
    throw new Error("Set EXPO_PUBLIC_API_BASE_URL to your API's /v1 URL and restart Expo.");
  }
  const params = new URLSearchParams({ limit: "20" });
  if (cursor) params.set("cursor", cursor);
  const headers: Record<string, string> = { Accept: "application/json" };
  if (user) headers.Authorization = `Bearer ${await user.getIdToken()}`;
  const response = await fetch(`${API_BASE_URL}/feed?${params}`, {
    headers,
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(
      response.status === 503
        ? "The quiz service is temporarily unavailable."
        : `Could not load quizzes (HTTP ${response.status}).`,
    );
  }

  return await response.json() as FeedResponse;
}

const styles = StyleSheet.create({
    safeArea: {
      flex: 1,
      backgroundColor: "#f7f7f1",
    },
    container: {
      paddingHorizontal: 22,
      paddingBottom: 32,
    },
    header: {
      minHeight: 72,
      flexDirection: "row",
      alignItems: "center",
      borderBottomWidth: 1,
      borderBottomColor: "#e5e6dc",
    },
    brandMark: {
      width: 34,
      height: 34,
      alignItems: "center",
      justifyContent: "center",
      borderRadius: 11,
      backgroundColor: "#d8ee73",
    },
    brandLetter: {
      color: "#222820",
      fontSize: 17,
      fontWeight: "800",
    },
    brandName: {
      marginLeft: 10,
      color: "#222820",
      fontSize: 16,
      fontWeight: "700",
    },
    buildLabel: {
      marginLeft: "auto",
      color: "#777b70",
      fontSize: 9,
      fontWeight: "700",
      letterSpacing: 1,
    },
    signOutButton: {
      minHeight: 34,
      marginLeft: "auto",
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: 10,
      borderRadius: 9,
      backgroundColor: "#eceee3",
    },
    signOutText: {
      color: "#59632c",
      fontSize: 11,
      fontWeight: "700",
    },
    intro: {
      paddingTop: 42,
      paddingBottom: 30,
    },
    eyebrow: {
      marginBottom: 18,
      color: "#59632c",
      fontSize: 10,
      fontWeight: "700",
      letterSpacing: 1,
    },
    title: {
      color: "#222820",
      fontSize: 46,
      fontWeight: "800",
      letterSpacing: -2.5,
      lineHeight: 50,
    },
    titleAccent: {
      color: "#59632c",
    },
    description: {
      maxWidth: 350,
      marginTop: 16,
      color: "#777b70",
      fontSize: 15,
      lineHeight: 23,
    },
    sectionHeading: {
      flexDirection: "row",
      alignItems: "baseline",
      justifyContent: "space-between",
      gap: 8,
      marginBottom: 14,
    },
    sectionTitle: {
      color: "#222820",
      fontSize: 21,
      fontWeight: "700",
    },
    sectionHint: {
      color: "#777b70",
      fontSize: 11,
    },
    authCard: {
      gap: 10,
      marginBottom: 28,
      padding: 16,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 16,
      backgroundColor: "#ffffff",
    },
    input: {
      minHeight: 48,
      paddingHorizontal: 12,
      borderWidth: 1,
      borderColor: "#dfe1d4",
      borderRadius: 10,
      color: "#222820",
      backgroundColor: "#fbfcf7",
    },
    primaryButton: {
      minHeight: 48,
      alignItems: "center",
      justifyContent: "center",
      borderRadius: 10,
      backgroundColor: "#d8ee73",
    },
    disabledButton: {
      opacity: 0.55,
    },
    secondaryButton: {
      minHeight: 44,
      alignItems: "center",
      justifyContent: "center",
    },
    secondaryText: {
      color: "#59632c",
      fontSize: 12,
      fontWeight: "700",
    },
    accountStrip: {
      minHeight: 46,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      gap: 8,
      marginBottom: 18,
      paddingHorizontal: 12,
      borderRadius: 10,
      backgroundColor: "#eceee3",
    },
    accountText: {
      flex: 1,
      color: "#59632c",
      fontSize: 12,
      fontWeight: "700",
    },
    retryInlineText: {
      color: "#8b3028",
      fontSize: 12,
      fontWeight: "700",
    },
    card: {
      marginBottom: 14,
      padding: 18,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 18,
      backgroundColor: "#ffffff",
    },
    cardTopline: {
      flexDirection: "row",
      justifyContent: "space-between",
      alignItems: "center",
      gap: 8,
    },
    topic: {
      flex: 1,
      color: "#59632c",
      fontSize: 10,
      fontWeight: "700",
      letterSpacing: 0.6,
    },
    preview: {
      color: "#777b70",
      fontSize: 8,
      fontWeight: "700",
      letterSpacing: 0.6,
    },
    examLabels: {
      marginTop: 10,
      color: "#59632c",
      fontSize: 11,
      lineHeight: 16,
    },
    question: {
      marginTop: 20,
      marginBottom: 16,
      color: "#222820",
      fontSize: 19,
      fontWeight: "700",
      lineHeight: 27,
    },
    option: {
      minHeight: 48,
      flexDirection: "row",
      alignItems: "center",
      gap: 10,
      marginBottom: 8,
      paddingHorizontal: 12,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 11,
    },
    optionCorrect: {
      borderColor: "#71833a",
      backgroundColor: "#edf5c9",
    },
    optionIncorrect: {
      borderColor: "#b75b50",
      backgroundColor: "#f8e8e5",
    },
    optionLetter: {
      width: 24,
      height: 24,
      overflow: "hidden",
      borderRadius: 8,
      backgroundColor: "#f0f2e7",
      color: "#59632c",
      fontSize: 12,
      fontWeight: "700",
      textAlign: "center",
      textAlignVertical: "center",
    },
    optionText: {
      flex: 1,
      color: "#42463d",
      fontSize: 13,
      lineHeight: 19,
    },
    result: {
      marginTop: 8,
      padding: 12,
      borderRadius: 10,
      backgroundColor: "#f5f6ef",
    },
    correctText: {
      color: "#59632c",
      fontSize: 13,
      fontWeight: "800",
    },
    incorrectText: {
      color: "#8b3028",
      fontSize: 13,
      fontWeight: "800",
    },
    explanation: {
      marginTop: 6,
      color: "#42463d",
      fontSize: 12,
      lineHeight: 18,
    },
    cardError: {
      marginTop: 6,
      color: "#8b3028",
      fontSize: 12,
    },
    cardFooter: {
      flexDirection: "row",
      justifyContent: "space-between",
      flexWrap: "wrap",
      gap: 8,
      marginTop: 10,
    },
    actions: {
      flexDirection: "row",
      gap: 8,
      marginTop: 14,
    },
    actionButton: {
      minHeight: 40,
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: 13,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 10,
      backgroundColor: "#ffffff",
    },
    actionSelected: {
      borderColor: "#c5d66e",
      backgroundColor: "#f3f8dc",
    },
    actionText: {
      color: "#59632c",
      fontSize: 11,
      fontWeight: "700",
    },
    actionTextSelected: {
      color: "#35401c",
    },
    author: {
      color: "#777b70",
      fontSize: 11,
      fontWeight: "700",
    },
    engagement: {
      color: "#777b70",
      fontSize: 11,
    },
    stateCard: {
      alignItems: "center",
      gap: 12,
      marginBottom: 14,
      padding: 22,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 16,
      backgroundColor: "#ffffff",
    },
    stateText: {
      color: "#777b70",
      fontSize: 13,
      textAlign: "center",
    },
    errorText: {
      color: "#8b3028",
      fontSize: 13,
      lineHeight: 19,
      textAlign: "center",
    },
    emptyHint: {
      color: "#777b70",
      fontSize: 12,
      lineHeight: 18,
      textAlign: "center",
    },
    retryButton: {
      minHeight: 44,
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: 18,
      borderRadius: 10,
      backgroundColor: "#d8ee73",
    },
    retryText: {
      color: "#222820",
      fontSize: 12,
      fontWeight: "700",
    },
    loadingMore: {
      flexDirection: "row",
      justifyContent: "center",
      alignItems: "center",
      gap: 10,
      paddingVertical: 18,
    },
    loadMoreButton: {
      minHeight: 48,
      alignItems: "center",
      justifyContent: "center",
      marginTop: 4,
      borderWidth: 1,
      borderColor: "#e5e6dc",
      borderRadius: 12,
      backgroundColor: "#ffffff",
    },
  });

function QuizCard({
  item,
  user,
  accountReady,
  busy,
  likeBusy,
  bookmarkBusy,
  likeActionDisabled,
  bookmarkActionDisabled,
  onSubmit,
  onToggleLike,
  onToggleBookmark,
  error,
  likeError,
  bookmarkError,
}: {
  item: FeedItem;
  user: User | null;
  accountReady: boolean;
  busy: boolean;
  likeBusy: boolean;
  bookmarkBusy: boolean;
  likeActionDisabled: boolean;
  bookmarkActionDisabled: boolean;
  onSubmit: (optionId: string) => void;
  onToggleLike: () => void;
  onToggleBookmark: () => void;
  error: string;
  likeError: string;
  bookmarkError: string;
}) {
  const attempt = item.attempt;
  return (
    <View style={styles.card}>
      <View style={styles.cardTopline}>
        <Text style={styles.topic}>
          {item.topics.map((topic) => topic.name).join(" · ") || "QUIZ"}
        </Text>
        <Text style={styles.preview}>{attempt ? "ANSWERED" : "ANSWER-SAFE"}</Text>
      </View>
      {item.exams.length ? (
        <Text style={styles.examLabels}>
          {item.exams.map((exam) => exam.title).join(" · ")}
        </Text>
      ) : null}
      <Text style={styles.question}>{item.quiz.stem}</Text>
      {item.quiz.options.map((option, index) => {
        const selected = attempt?.selectedOptionId === option.id;
        return (
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ selected, disabled: Boolean(attempt) || busy }}
            disabled={Boolean(attempt) || busy || !user || !accountReady}
            key={option.id}
            onPress={() => onSubmit(option.id)}
            style={[
              styles.option,
              selected
                ? attempt.correct
                  ? styles.optionCorrect
                  : styles.optionIncorrect
                : null,
            ]}
          >
            <Text style={styles.optionLetter}>{String.fromCharCode(65 + index)}</Text>
            <Text style={styles.optionText}>{option.text}</Text>
          </Pressable>
        );
      })}
      {attempt ? (
        <View style={styles.result} accessibilityLiveRegion="polite">
          <Text style={attempt.correct ? styles.correctText : styles.incorrectText}>
            {attempt.correct ? "Correct" : "Not quite"}
          </Text>
          {attempt.explanation ? (
            <Text style={styles.explanation}>{attempt.explanation}</Text>
          ) : null}
        </View>
      ) : null}
      {error ? <Text style={styles.cardError}>{error}</Text> : null}
      <View style={styles.actions}>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{
            selected: item.likedByMe,
            disabled: !user || !accountReady || likeActionDisabled,
          }}
          disabled={!user || !accountReady || likeActionDisabled}
          onPress={onToggleLike}
          style={[styles.actionButton, item.likedByMe ? styles.actionSelected : null]}
        >
          <Text style={[styles.actionText, item.likedByMe ? styles.actionTextSelected : null]}>
            {likeBusy ? "Saving..." : item.likedByMe ? "Liked" : "Like"} · {item.likeCount}
          </Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{
            selected: item.bookmarkedByMe,
            disabled: !user || !accountReady || bookmarkActionDisabled,
          }}
          disabled={!user || !accountReady || bookmarkActionDisabled}
          onPress={onToggleBookmark}
          style={[styles.actionButton, item.bookmarkedByMe ? styles.actionSelected : null]}
        >
          <Text style={[styles.actionText, item.bookmarkedByMe ? styles.actionTextSelected : null]}>
            {bookmarkBusy ? "Saving..." : item.bookmarkedByMe ? "Saved" : "Save"}
          </Text>
        </Pressable>
      </View>
      {!user ? <Text style={styles.emptyHint}>Sign in to like or save this quiz.</Text> : null}
      {likeError ? <Text style={styles.cardError}>{likeError}</Text> : null}
      {bookmarkError ? <Text style={styles.cardError}>{bookmarkError}</Text> : null}
      <View style={styles.cardFooter}>
        <Text style={styles.author}>{item.quiz.authorLabel ?? "Social Quiz"}</Text>
        <Text style={styles.engagement}>
          {item.likeCount} likes · {item.commentCount} comments
        </Text>
      </View>
    </View>
  );
}

export default function App() {
  const [{ auth, error: authConfigError }] = useState(firebaseAuth);
  const [user, setUser] = useState<User | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [items, setItems] = useState<FeedItem[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(API_BASE_URL));
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(
    API_BASE_URL ? "" : "Set EXPO_PUBLIC_API_BASE_URL to your API's /v1 URL and restart Expo.",
  );
  const [accountReady, setAccountReady] = useState(false);
  const [accountError, setAccountError] = useState("");
  const [accountRetry, setAccountRetry] = useState(0);
  const [busyQuizId, setBusyQuizId] = useState<string | null>(null);
  const [quizErrors, setQuizErrors] = useState<Record<string, string>>({});
  const [likeBusyId, setLikeBusyId] = useState<string | null>(null);
  const [bookmarkBusyId, setBookmarkBusyId] = useState<string | null>(null);
  const [likeErrors, setLikeErrors] = useState<Record<string, string>>({});
  const [bookmarkErrors, setBookmarkErrors] = useState<Record<string, string>>({});
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [createMode, setCreateMode] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");
  const requestGeneration = useRef(0);
  const requestKeys = useRef<Record<string, string>>({});
  const activeUserId = useRef<string | null>(null);

  useEffect(() => {
    if (!auth) {
      setAuthLoading(false);
      return;
    }
    return onAuthStateChanged(auth, (nextUser) => {
      if (activeUserId.current !== nextUser?.uid) {
        activeUserId.current = nextUser?.uid ?? null;
        setItems([]);
        setNextCursor(null);
        setQuizErrors({});
        setLikeErrors({});
        setBookmarkErrors({});
        setLikeBusyId(null);
        setBookmarkBusyId(null);
        requestKeys.current = {};
      }
      setUser(nextUser);
      setAuthLoading(false);
    });
  }, [auth]);

  useEffect(() => {
    if (!user || !API_BASE_URL) {
      setAccountReady(false);
      setAccountError("");
      return;
    }
    let active = true;
    setAccountReady(false);
    setAccountError("");
    void (async () => {
      try {
        const token = await user.getIdToken();
        const response = await fetch(`${API_BASE_URL}/me/bootstrap`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!response.ok) throw new Error("Could not load your account. Please retry.");
        const data = await response.json() as { id?: unknown };
        if (typeof data.id !== "string") throw new Error("Your learner profile is incomplete.");
        if (active) setAccountReady(true);
      } catch (caught) {
        if (active) {
          setAccountReady(false);
          setAccountError(caught instanceof Error ? caught.message : "Could not load your account.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [user, accountRetry]);

  const loadFeed = useCallback(async (cursor?: string, append = false) => {
    const requestId = ++requestGeneration.current;
    try {
      const result = await fetchFeedPage(user, cursor);
      if (requestId !== requestGeneration.current) return;
      setItems((previous) => append ? [...previous, ...result.items] : result.items);
      setNextCursor(result.nextCursor);
      setError("");
    } catch (caught) {
      if (requestId === requestGeneration.current) {
        setError(caught instanceof Error ? caught.message : "Could not load quizzes.");
      }
    } finally {
      if (requestId === requestGeneration.current) {
        setLoading(false);
        setRefreshing(false);
        setLoadingMore(false);
      }
    }
  }, [user]);

  useEffect(() => {
    if (!API_BASE_URL) return;
    setLoading(true);
    void loadFeed();
  }, [loadFeed]);

  const refresh = useCallback(() => {
    if (refreshing) return;
    setRefreshing(true);
    void loadFeed();
  }, [loadFeed, refreshing]);

  const loadMore = useCallback(() => {
    if (!nextCursor || loadingMore || loading || refreshing) return;
    setLoadingMore(true);
    void loadFeed(nextCursor, true);
  }, [loadFeed, loading, loadingMore, nextCursor, refreshing]);

  async function submitAnswer(item: FeedItem, optionId: string) {
    if (!user || !API_BASE_URL || !accountReady || busyQuizId) return;
    const uid = user.uid;
    setBusyQuizId(item.quiz.id);
    setQuizErrors((previous) => ({ ...previous, [item.quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const key = `${item.quiz.id}:${optionId}`;
      const requestKey = requestKeys.current[key] ?? Crypto.randomUUID();
      requestKeys.current[key] = requestKey;
      const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
      let response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/attempt`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          questionVersionId: item.quiz.questionVersionId,
          optionId,
          idempotencyKey: requestKey,
        }),
      });
      if (response.status === 409) {
        response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/attempt`, { headers });
      }
      if (!response.ok) throw new Error("Could not save your answer. Please retry.");
      const attempt = await response.json() as Attempt;
      if (activeUserId.current !== uid) return;
      setItems((previous) => previous.map((current) =>
        current.quiz.id === item.quiz.id ? { ...current, attempt } : current,
      ));
    } catch (caught) {
      if (activeUserId.current === uid) {
        setQuizErrors((previous) => ({
          ...previous,
          [item.quiz.id]: caught instanceof Error ? caught.message : "Could not save your answer.",
        }));
      }
    } finally {
      setBusyQuizId(null);
    }
  }

  async function toggleLike(item: FeedItem) {
    if (!user || !API_BASE_URL || !accountReady || likeBusyId) return;
    const uid = user.uid;
    setLikeBusyId(item.quiz.id);
    setLikeErrors((previous) => ({ ...previous, [item.quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/like`, {
        method: item.likedByMe ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not update your like. Please retry.");
      const state = await response.json() as LikeResponse;
      if (activeUserId.current !== uid) return;
      setItems((previous) => previous.map((current) =>
        current.quiz.id === item.quiz.id
          ? { ...current, likedByMe: state.liked, likeCount: state.likeCount }
          : current,
      ));
    } catch (caught) {
      if (activeUserId.current === uid) {
        setLikeErrors((previous) => ({
          ...previous,
          [item.quiz.id]: caught instanceof Error ? caught.message : "Could not update your like.",
        }));
      }
    } finally {
      if (activeUserId.current === uid) setLikeBusyId(null);
    }
  }

  async function toggleBookmark(item: FeedItem) {
    if (!user || !API_BASE_URL || !accountReady || bookmarkBusyId) return;
    const uid = user.uid;
    setBookmarkBusyId(item.quiz.id);
    setBookmarkErrors((previous) => ({ ...previous, [item.quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/bookmark`, {
        method: item.bookmarkedByMe ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not update your saved quizzes. Please retry.");
      const state = await response.json() as BookmarkResponse;
      if (activeUserId.current !== uid) return;
      setItems((previous) => previous.map((current) =>
        current.quiz.id === item.quiz.id
          ? { ...current, bookmarkedByMe: state.bookmarked }
          : current,
      ));
    } catch (caught) {
      if (activeUserId.current === uid) {
        setBookmarkErrors((previous) => ({
          ...previous,
          [item.quiz.id]: caught instanceof Error
            ? caught.message
            : "Could not update your saved quizzes.",
        }));
      }
    } finally {
      if (activeUserId.current === uid) setBookmarkBusyId(null);
    }
  }

  async function handleAuthSubmit() {
    if (!auth) return;
    setAuthBusy(true);
    setAuthError("");
    try {
      if (createMode) {
        await createUserWithEmailAndPassword(auth, email.trim(), password);
      } else {
        await signInWithEmailAndPassword(auth, email.trim(), password);
      }
      setPassword("");
    } catch (caught) {
      setAuthError(caught instanceof Error ? caught.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleSignOut() {
    if (!auth) return;
    setAuthBusy(true);
    setAuthError("");
    try {
      await signOut(auth);
    } catch {
      setAuthError("Could not sign out. Please try again.");
    } finally {
      setAuthBusy(false);
    }
  }

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar style="dark" />
      <FlatList
        contentContainerStyle={styles.container}
        data={items}
        keyExtractor={(item) => item.quiz.id}
        renderItem={({ item }) => (
          <QuizCard
            item={item}
            user={user}
            accountReady={accountReady}
            busy={busyQuizId === item.quiz.id}
            likeBusy={likeBusyId === item.quiz.id}
            bookmarkBusy={bookmarkBusyId === item.quiz.id}
            likeActionDisabled={Boolean(likeBusyId)}
            bookmarkActionDisabled={Boolean(bookmarkBusyId)}
            onSubmit={(optionId) => void submitAnswer(item, optionId)}
            onToggleLike={() => void toggleLike(item)}
            onToggleBookmark={() => void toggleBookmark(item)}
            error={quizErrors[item.quiz.id] ?? ""}
            likeError={likeErrors[item.quiz.id] ?? ""}
            bookmarkError={bookmarkErrors[item.quiz.id] ?? ""}
          />
        )}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor="#59632c" />
        }
        ListHeaderComponent={
          <View>
            <View style={styles.header}>
              <View style={styles.brandMark}>
                <Text style={styles.brandLetter}>Q</Text>
              </View>
              <Text style={styles.brandName}>Social Quiz</Text>
              {user ? (
                <Pressable
                  accessibilityRole="button"
                  disabled={authBusy}
                  onPress={() => void handleSignOut()}
                  style={styles.signOutButton}
                >
                  <Text style={styles.signOutText}>{authBusy ? "..." : "Sign out"}</Text>
                </Pressable>
              ) : (
                <Text style={styles.buildLabel}>LIVE FEED</Text>
              )}
            </View>
            <View style={styles.intro}>
              <Text style={styles.eyebrow}>A LITTLE LEARNING, EVERY DAY</Text>
              <Text style={styles.title}>
                Make your{"\n"}scroll <Text style={styles.titleAccent}>smarter.</Text>
              </Text>
              <Text style={styles.description}>
                Discover reviewed quizzes from the shared Social Quiz feed.
              </Text>
            </View>
            {authLoading ? (
              <View style={styles.authCard}>
                <ActivityIndicator color="#59632c" />
                <Text style={styles.stateText}>Restoring your sign-in...</Text>
              </View>
            ) : !user ? (
              <View style={styles.authCard}>
                <Text style={styles.sectionTitle}>
                  {createMode ? "Create your account" : "Continue learning"}
                </Text>
                {authConfigError ? (
                  <Text style={styles.errorText}>{authConfigError}</Text>
                ) : (
                  <>
                    <TextInput
                      accessibilityLabel="Email"
                      autoCapitalize="none"
                      autoComplete="email"
                      keyboardType="email-address"
                      onChangeText={setEmail}
                      placeholder="Email"
                      placeholderTextColor="#777b70"
                      style={styles.input}
                      value={email}
                    />
                    <TextInput
                      accessibilityLabel="Password"
                      autoComplete={createMode ? "new-password" : "current-password"}
                      onChangeText={setPassword}
                      placeholder="Password"
                      placeholderTextColor="#777b70"
                      secureTextEntry
                      style={styles.input}
                      value={password}
                    />
                    {authError ? <Text style={styles.errorText}>{authError}</Text> : null}
                    <Pressable
                      accessibilityRole="button"
                      disabled={authBusy || !email.trim() || password.length < 6}
                      onPress={() => void handleAuthSubmit()}
                      style={[styles.primaryButton, authBusy ? styles.disabledButton : null]}
                    >
                      <Text style={styles.retryText}>
                        {authBusy ? "Please wait..." : createMode ? "Create account" : "Sign in"}
                      </Text>
                    </Pressable>
                    <Pressable
                      accessibilityRole="button"
                      disabled={authBusy}
                      onPress={() => setCreateMode((value) => !value)}
                      style={styles.secondaryButton}
                    >
                      <Text style={styles.secondaryText}>
                        {createMode ? "Use existing account" : "Create an account"}
                      </Text>
                    </Pressable>
                  </>
                )}
              </View>
            ) : (
              <View style={styles.accountStrip}>
                <Text style={styles.accountText}>
                  {user.email ?? user.displayName ?? "Signed in"}
                </Text>
                {!accountReady && accountError ? (
                  <Pressable
                    accessibilityRole="button"
                    onPress={() => setAccountRetry((value) => value + 1)}
                  >
                    <Text style={styles.retryInlineText}>Retry account</Text>
                  </Pressable>
                ) : null}
                {!accountReady && !accountError ? (
                  <ActivityIndicator size="small" color="#59632c" />
                ) : null}
              </View>
            )}
            <View style={styles.sectionHeading}>
              <Text style={styles.sectionTitle}>Your quiz feed</Text>
              <Text style={styles.sectionHint}>Pull down to refresh</Text>
            </View>
            {loading ? (
              <View style={styles.stateCard} accessibilityRole="progressbar">
                <ActivityIndicator color="#59632c" />
                <Text style={styles.stateText}>Loading reviewed quizzes...</Text>
              </View>
            ) : null}
            {!loading && error ? (
              <View style={styles.stateCard} accessibilityLiveRegion="polite">
                <Text style={styles.errorText}>{error}</Text>
                {API_BASE_URL ? (
                  <Pressable
                    accessibilityRole="button"
                    onPress={() => {
                      setLoading(true);
                      void loadFeed();
                    }}
                    style={styles.retryButton}
                  >
                    <Text style={styles.retryText}>Try again</Text>
                  </Pressable>
                ) : null}
              </View>
            ) : null}
            {!loading && !error && items.length === 0 ? (
              <View style={styles.stateCard} accessibilityLiveRegion="polite">
                <Text style={styles.stateText}>No public quizzes yet.</Text>
                <Text style={styles.emptyHint}>
                  Reviewed quizzes will appear here when available.
                </Text>
              </View>
            ) : null}
          </View>
        }
        ListFooterComponent={
          <View>
            {loadingMore ? (
              <View style={styles.loadingMore}>
                <ActivityIndicator color="#59632c" />
                <Text style={styles.stateText}>Loading more quizzes...</Text>
              </View>
            ) : null}
            {!loading && !error && nextCursor ? (
              <Pressable
                accessibilityRole="button"
                disabled={loadingMore}
                onPress={loadMore}
                style={styles.loadMoreButton}
              >
                <Text style={styles.retryText}>Load more quizzes</Text>
              </Pressable>
            ) : null}
          </View>
        }
      />
    </SafeAreaView>
  );
}
