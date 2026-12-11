import { useCallback, useEffect, useRef, useState } from "react";
import { StatusBar } from "expo-status-bar";
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  SafeAreaView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import type { ApiPaths } from "@social-quiz/api-client";

type FeedResponse =
  ApiPaths["/v1/feed"]["get"]["responses"][200]["content"]["application/json"];
type FeedItem = FeedResponse["items"][number];

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL?.replace(/\/+$/, "");

async function fetchFeedPage(cursor?: string): Promise<FeedResponse> {
  if (!API_BASE_URL) {
    throw new Error("Set EXPO_PUBLIC_API_BASE_URL to your API's /v1 URL and restart Expo.");
  }
  const params = new URLSearchParams({ limit: "20" });
  if (cursor) params.set("cursor", cursor);
  const response = await fetch(`${API_BASE_URL}/feed?${params}`, {
    headers: { Accept: "application/json" },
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

function QuizCard({ item }: { item: FeedItem }) {
  return (
    <View style={styles.card}>
      <View style={styles.cardTopline}>
        <Text style={styles.topic}>
          {item.topics.map((topic) => topic.name).join(" · ") || "QUIZ"}
        </Text>
        <Text style={styles.preview}>ANSWER-SAFE</Text>
      </View>
      {item.exams.length ? (
        <Text style={styles.examLabels}>
          {item.exams.map((exam) => exam.title).join(" · ")}
        </Text>
      ) : null}
      <Text style={styles.question}>{item.quiz.stem}</Text>
      {item.quiz.options.map((option, index) => (
        <View key={option.id} style={styles.option}>
          <Text style={styles.optionLetter}>{String.fromCharCode(65 + index)}</Text>
          <Text style={styles.optionText}>{option.text}</Text>
        </View>
      ))}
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
  const [items, setItems] = useState<FeedItem[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(API_BASE_URL));
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(
    API_BASE_URL ? "" : "Set EXPO_PUBLIC_API_BASE_URL to your API's /v1 URL and restart Expo.",
  );
  const requestGeneration = useRef(0);

  const loadFeed = useCallback(async (cursor?: string, append = false) => {
    const requestId = ++requestGeneration.current;
    try {
      const result = await fetchFeedPage(cursor);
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
  }, []);

  useEffect(() => {
    let active = true;
    if (!API_BASE_URL) return () => {
      active = false;
    };
    const requestId = ++requestGeneration.current;
    fetchFeedPage()
      .then((result) => {
        if (!active || requestId !== requestGeneration.current) return;
        setItems(result.items);
        setNextCursor(result.nextCursor);
        setError("");
      })
      .catch((caught: unknown) => {
        if (active && requestId === requestGeneration.current) {
          setError(caught instanceof Error ? caught.message : "Could not load quizzes.");
        }
      })
      .finally(() => {
        if (active && requestId === requestGeneration.current) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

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

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar style="dark" />
      <FlatList
        contentContainerStyle={styles.container}
        data={items}
        keyExtractor={(item) => item.quiz.id}
        renderItem={({ item }) => <QuizCard item={item} />}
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
              <Text style={styles.buildLabel}>LIVE FEED</Text>
            </View>
            <View style={styles.intro}>
              <Text style={styles.eyebrow}>A LITTLE LEARNING, EVERY DAY</Text>
              <Text style={styles.title}>
                Make your{"\n"}scroll <Text style={styles.titleAccent}>smarter.</Text>
              </Text>
              <Text style={styles.description}>
                Discover reviewed quizzes from the shared Social Quiz feed.
                Answers stay hidden until you submit them.
              </Text>
            </View>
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
            <Text style={styles.footer}>Sign-in and answering are coming next.</Text>
          </View>
        }
      />
    </SafeAreaView>
  );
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
  cardFooter: {
    flexDirection: "row",
    justifyContent: "space-between",
    flexWrap: "wrap",
    gap: 8,
    marginTop: 10,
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
  footer: {
    marginTop: 24,
    color: "#777b70",
    fontSize: 11,
    textAlign: "center",
  },
});
