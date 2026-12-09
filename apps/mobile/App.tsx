import { StatusBar } from "expo-status-bar";
import { SafeAreaView, ScrollView, StyleSheet, Text, View } from "react-native";

export default function App() {
  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar style="dark" />
      <ScrollView contentContainerStyle={styles.container}>
        <View style={styles.header}>
          <View style={styles.brandMark}>
            <Text style={styles.brandLetter}>Q</Text>
          </View>
          <Text style={styles.brandName}>Social Quiz</Text>
          <Text style={styles.buildLabel}>EARLY BUILD</Text>
        </View>

        <View style={styles.intro}>
          <Text style={styles.eyebrow}>A LITTLE LEARNING, EVERY DAY</Text>
          <Text style={styles.title}>
            Make your{"\n"}scroll <Text style={styles.titleAccent}>smarter.</Text>
          </Text>
          <Text style={styles.description}>
            Short quizzes and thoughtful explanations, built for curious minds
            and exam preparation.
          </Text>
        </View>

        <View style={styles.card}>
          <View style={styles.cardTopline}>
            <Text style={styles.topic}>GENERAL KNOWLEDGE</Text>
            <Text style={styles.preview}>SAMPLE PREVIEW</Text>
          </View>
          <Text style={styles.questionNumber}>QUESTION 01</Text>
          <Text style={styles.question}>Which of these numbers is prime?</Text>
          {["A    2", "B    4", "C    9", "D    15"].map((option) => (
            <View key={option} style={styles.option}>
              <Text style={styles.optionText}>{option}</Text>
            </View>
          ))}
          <Text style={styles.note}>
            Answer submission will be connected in the next build.
          </Text>
        </View>

        <Text style={styles.footer}>Learn something new today.</Text>
      </ScrollView>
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
    paddingTop: 54,
    paddingBottom: 34,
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
    fontSize: 52,
    fontWeight: "800",
    letterSpacing: -3,
    lineHeight: 54,
  },
  titleAccent: {
    color: "#59632c",
  },
  description: {
    maxWidth: 350,
    marginTop: 18,
    color: "#777b70",
    fontSize: 15,
    lineHeight: 23,
  },
  card: {
    padding: 20,
    borderWidth: 1,
    borderColor: "#e5e6dc",
    borderRadius: 20,
    backgroundColor: "#ffffff",
  },
  cardTopline: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 8,
  },
  topic: {
    color: "#59632c",
    fontSize: 9,
    fontWeight: "700",
    letterSpacing: 1,
  },
  preview: {
    color: "#777b70",
    fontSize: 8,
    fontWeight: "700",
    letterSpacing: 0.7,
  },
  questionNumber: {
    marginTop: 34,
    marginBottom: 8,
    color: "#777b70",
    fontSize: 9,
    fontWeight: "700",
    letterSpacing: 1,
  },
  question: {
    marginBottom: 18,
    color: "#222820",
    fontSize: 21,
    fontWeight: "700",
    lineHeight: 28,
  },
  option: {
    minHeight: 45,
    justifyContent: "center",
    marginBottom: 8,
    paddingHorizontal: 12,
    borderWidth: 1,
    borderColor: "#e5e6dc",
    borderRadius: 11,
  },
  optionText: {
    color: "#777b70",
    fontSize: 13,
  },
  note: {
    marginTop: 8,
    color: "#777b70",
    fontSize: 11,
    lineHeight: 16,
  },
  footer: {
    marginTop: 28,
    color: "#777b70",
    fontSize: 11,
  },
});
