"use client";

import { useEffect, useState } from "react";

export type DraftTopic = { id: string; name: string; active: boolean };
export type DraftExamMapping = {
  nodeId: string;
  nodeTitle: string;
  cycleId: string;
  cycleTitle: string;
  trackTitle: string;
  syllabusVersion: number;
  selectable: boolean;
  reviewState: string;
};

type Topic = { id: string; name: string };
type Cycle = { id: string; title: string; trackTitle: string };
type Node = { id: string; title: string; children: Node[] };
type Syllabus = { versionNumber: number; isComplete: boolean; scope: string; nodes: Node[] };
type Catalogue = {
  items: Array<{
    title: string;
    cycles: Array<{ id: string; title: string; currentSyllabusVersionId: string | null }>;
  }>;
  nextCursor: string | null;
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

function leaves(nodes: Node[], parents: string[] = []): Array<{ id: string; title: string }> {
  return nodes.flatMap((node) => {
    const path = [...parents, node.title];
    return node.children.length ? leaves(node.children, path) : [{ id: node.id, title: path.join(" / ") }];
  });
}

export function CategoryPicker({ topics, examMappings, onTopicsChange, onExamMappingsChange }: {
  topics: DraftTopic[];
  examMappings: DraftExamMapping[];
  onTopicsChange: (topics: DraftTopic[]) => void;
  onExamMappingsChange: (mappings: DraftExamMapping[]) => void;
}) {
  const [availableTopics, setAvailableTopics] = useState<Topic[] | null>(null);
  const [cycles, setCycles] = useState<Cycle[] | null>(null);
  const [catalogueError, setCatalogueError] = useState("");
  const [retry, setRetry] = useState(0);
  const [cycleId, setCycleId] = useState("");
  const [syllabus, setSyllabus] = useState<Syllabus | null>(null);
  const [syllabusError, setSyllabusError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setAvailableTopics(null);
    setCycles(null);
    setCatalogueError("");
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The category service is not configured.");
        const topicResponse = await fetch(`${API_BASE_URL}/topics`, { signal: controller.signal });
        if (!topicResponse.ok) throw new Error("Could not load social topics.");
        const result = await topicResponse.json() as Topic[];
        if (!controller.signal.aborted) setAvailableTopics(result);
        const allCycles: Cycle[] = [];
        let cursor: string | null = null;
        do {
          const params = new URLSearchParams({ limit: "50" });
          if (cursor) params.set("cursor", cursor);
          const response = await fetch(`${API_BASE_URL}/exams?${params}`, { signal: controller.signal });
          if (!response.ok) throw new Error("Could not load exams.");
          const page = await response.json() as Catalogue;
          allCycles.push(...page.items.flatMap((track) => track.cycles
            .filter((cycle) => cycle.currentSyllabusVersionId)
            .map((cycle) => ({ id: cycle.id, title: cycle.title, trackTitle: track.title }))));
          cursor = page.nextCursor;
        } while (cursor);
        if (!controller.signal.aborted) setCycles(allCycles);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setCatalogueError(caught instanceof Error ? caught.message : "Could not load categories.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [retry]);

  useEffect(() => {
    const controller = new AbortController();
    setSyllabus(null);
    setSyllabusError("");
    if (!cycleId) return () => controller.abort();
    async function load() {
      try {
        const response = await fetch(`${API_BASE_URL}/exam-cycles/${cycleId}/syllabus`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("The current reviewed syllabus could not be loaded.");
        const result = await response.json() as Syllabus;
        if (!controller.signal.aborted) setSyllabus(result);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setSyllabusError(caught instanceof Error ? caught.message : "Could not load the syllabus.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [cycleId, retry]);

  const cycle = cycles?.find((item) => item.id === cycleId);
  return (
    <section aria-labelledby="creator-categories">
      <h3 id="creator-categories">Discovery categories (optional)</h3>
      <p>Social topics appear after approval. Exam topics are proposals reviewed separately.</p>
      {catalogueError ? (
        <p role="alert">{catalogueError}{" "}
          <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry categories</button>
        </p>
      ) : null}
      <fieldset className="creator-option-fieldset">
        <legend>Social topics (up to 10)</legend>
        {!availableTopics && !catalogueError ? <p role="status">Loading topics...</p> : null}
        {availableTopics?.length === 0 ? <p>No social topics are available yet.</p> : null}
        {availableTopics?.map((topic) => {
          const checked = topics.some((item) => item.id === topic.id);
          return (
            <label className="creator-attestation" key={topic.id}>
              <input type="checkbox" checked={checked} disabled={!checked && topics.length >= 10}
                onChange={() => onTopicsChange(checked
                  ? topics.filter((item) => item.id !== topic.id)
                  : [...topics, { ...topic, active: true }])} />
              {topic.name}
            </label>
          );
        })}
        {topics.filter((topic) => !availableTopics || !availableTopics.some((item) => item.id === topic.id))
          .map((topic) => (
            <label className="creator-attestation" key={topic.id}>
              <input type="checkbox" checked onChange={() => onTopicsChange(
                topics.filter((item) => item.id !== topic.id)
              )} />
              {topic.name}{availableTopics ? " (no longer available; remove to save)" : " (selected)"}
            </label>
          ))}
      </fieldset>
      <label htmlFor="creator-exam-cycle">Exam cycle</label>
      <select id="creator-exam-cycle" value={cycleId} onChange={(event) => setCycleId(event.target.value)}>
        <option value="">Select a reviewed syllabus</option>
        {cycles?.map((item) => (
          <option value={item.id} key={item.id}>{item.trackTitle} — {item.title}</option>
        ))}
      </select>
      {!cycles && !catalogueError ? <p role="status">Loading exams...</p> : null}
      {cycles?.length === 0 ? <p>No reviewed exam syllabuses are available yet.</p> : null}
      {cycleId && !syllabus && !syllabusError ? <p role="status">Loading syllabus...</p> : null}
      {syllabusError ? <p role="alert">{syllabusError}{" "}
        <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry syllabus</button>
      </p> : null}
      {syllabus && cycle ? (
        <fieldset className="creator-option-fieldset">
          <legend>Propose syllabus topics (up to 10 total)</legend>
          <p>Version {syllabus.versionNumber}; {syllabus.isComplete ? "complete" : "partial"}: {syllabus.scope}</p>
          {leaves(syllabus.nodes).length === 0 ? <p>No syllabus topics are available.</p> : null}
          {leaves(syllabus.nodes).map((node) => {
            const checked = examMappings.some((mapping) => mapping.nodeId === node.id);
            return (
              <label className="creator-attestation" key={node.id}>
                <input type="checkbox" checked={checked}
                  disabled={!checked && examMappings.length >= 10}
                  onChange={() => onExamMappingsChange(checked
                    ? examMappings.filter((mapping) => mapping.nodeId !== node.id)
                    : [...examMappings, {
                      nodeId: node.id, nodeTitle: node.title, cycleId: cycle.id,
                      cycleTitle: cycle.title, trackTitle: cycle.trackTitle,
                      syllabusVersion: syllabus.versionNumber, selectable: true, reviewState: "DRAFT",
                    }])} />
                {node.title}
              </label>
            );
          })}
        </fieldset>
      ) : null}
      {examMappings.length ? (
        <div>
          <p>Selected exam proposals:</p>
          <ul>
            {examMappings.map((mapping) => (
              <li key={mapping.nodeId}>
                {mapping.trackTitle} / {mapping.cycleTitle} / {mapping.nodeTitle}
                {!mapping.selectable ? " (no longer available; remove to save)" : ""}{" "}
                <button type="button" onClick={() => onExamMappingsChange(
                  examMappings.filter((item) => item.nodeId !== mapping.nodeId)
                )}>Remove</button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
