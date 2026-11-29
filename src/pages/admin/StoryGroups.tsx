import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Loader2, FileText, Layers, Sparkles, AlertTriangle, ExternalLink } from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { api } from '@/lib/api';

interface GroupedStory {
  id: string;
  title: string;
  slug: string;
  excerpt?: string;
  bodyLength: number;
  wordCount: number;
  bucket: 'full' | 'teaser';
  aiReady: boolean;
  reason: string;
  source: string;
  sourcesUsed: string[];
  sourceUrls: string[];
  topic?: string;
  category?: string;
  isEdited: boolean;
  publishedAt?: string | null;
}

interface GroupedStoriesResponse {
  groups: { full: GroupedStory[]; teaser: GroupedStory[] };
  counts: {
    total: number;
    full: number;
    teaser: number;
    aiReady: number;
    edited: number;
  };
  thresholds: { fullStoryMinChars: number; teaserMinChars: number };
}

const fetchGroupedStories = (): Promise<GroupedStoriesResponse> =>
  api.getGroupedStories();

function StoryRow({ story }: { story: GroupedStory }) {
  return (
    <div className="border-b last:border-b-0 py-3 flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-gray-900 truncate">
            {story.title || '(untitled)'}
          </span>
          {story.isEdited && (
            <span className="shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-800">
              edited
            </span>
          )}
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-500">
          <span>{story.bodyLength.toLocaleString()} chars</span>
          <span>{story.wordCount.toLocaleString()} words</span>
          <span className="text-gray-400">{story.source}</span>
          {story.sourceUrls[0] && (
            <a
              href={story.sourceUrls[0]}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-blue-600 hover:underline"
            >
              source
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

export default function StoryGroups() {
  const { user } = useAuth();
  const [tab, setTab] = useState<'full' | 'teaser'>('full');

  const { data, isLoading, error, refetch, isFetching } = useQuery<GroupedStoriesResponse>({
    queryKey: ['grouped-stories'],
    queryFn: fetchGroupedStories,
    enabled: !!user,
  });

  const counts = data?.counts;
  const stories = data?.groups[tab] ?? [];
  const thresholds = data?.thresholds;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Story Queue</h1>
          <p className="mt-1 text-sm text-gray-600">
            Ingested stories grouped by content depth. Send only{' '}
            <span className="font-medium">full-body</span> stories to the AI generator — teasers
            lack the text needed for accurate, fact-checked output.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => refetch()}
          disabled={isFetching}
          className="self-start"
        >
          {isFetching ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
          Refresh
        </Button>
      </div>

      {error && (
        <Card className="border-red-200 bg-red-50">
          <CardContent className="py-4 text-sm text-red-700">
            Could not load grouped stories: {String((error as Error)?.message || error)}
          </CardContent>
        </Card>
      )}

      {/* Counts */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              <Layers className="h-3.5 w-3.5" />
              Total
            </div>
            <div className="mt-1 text-2xl font-bold text-gray-900">{counts?.total ?? '—'}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              <FileText className="h-3.5 w-3.5" />
              Full body
            </div>
            <div className="mt-1 text-2xl font-bold text-green-700">{counts?.full ?? '—'}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              <AlertTriangle className="h-3.5 w-3.5" />
              Teaser only
            </div>
            <div className="mt-1 text-2xl font-bold text-amber-600">{counts?.teaser ?? '—'}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              <Sparkles className="h-3.5 w-3.5" />
              AI-ready
            </div>
            <div className="mt-1 text-2xl font-bold text-blue-700">{counts?.aiReady ?? '—'}</div>
          </CardContent>
        </Card>
      </div>

      {thresholds && (
        <p className="text-xs text-gray-500">
          Full body = {thresholds.fullStoryMinChars.toLocaleString()}+ characters of extracted
          article text. Run the body backfill in the backend to promote teasers.
        </p>
      )}

      {/* Tabs */}
      <div className="flex gap-2 border-b">
        <button
          type="button"
          onClick={() => setTab('full')}
          className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium transition-colors ${
            tab === 'full'
              ? 'border-gray-900 text-gray-900'
              : 'border-transparent text-gray-500 hover:text-gray-700'
          }`}
        >
          Full stories ({counts?.full ?? 0})
        </button>
        <button
          type="button"
          onClick={() => setTab('teaser')}
          className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium transition-colors ${
            tab === 'teaser'
              ? 'border-gray-900 text-gray-900'
              : 'border-transparent text-gray-500 hover:text-gray-700'
          }`}
        >
          Teasers ({counts?.teaser ?? 0})
        </button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            {tab === 'full' ? 'Ready for AI generation' : 'Needs a full body before generation'}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex items-center justify-center py-10 text-sm text-gray-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              Loading stories…
            </div>
          ) : stories.length === 0 ? (
            <p className="py-8 text-center text-sm text-gray-500">
              {tab === 'full'
                ? 'No full-body stories yet. Run the backfill script to extract article text.'
                : 'No teaser-only stories remaining.'}
            </p>
          ) : (
            <div>
              {stories.map((story) => (
                <StoryRow key={story.id} story={story} />
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <p className="text-xs text-gray-500">
        AI-ready stories can be queued from the{' '}
        <Link to="/admin/ai-generator" className="text-blue-600 hover:underline">
          AI Generator
        </Link>
        .
      </p>
    </div>
  );
}