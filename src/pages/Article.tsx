import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { getPublishedArticle } from '@/lib/api';
import { validateSlug } from '@/lib/security';
import { PortableText, PortableTextComponents } from '@portabletext/react';
import type { PortableTextBlock } from '@portabletext/types';
import Header from '../components/Header';
import Footer from '../components/Footer';
import { Loader2, Calendar, User } from 'lucide-react';
import { ArticlePageSkeleton } from '../components/SkeletonLoaders';

// Types - matching the backend API structure
interface ArticleData {
  id: string;
  title: string;
  slug?: { current: string };
  publishedAt: string;
  mainImage?: { asset?: { _ref: string } };
  author?: {
    name: string;
    image?: { asset?: { _ref: string } };
  };
  categories?: { title: string }[];
  body: PortableTextBlock[];
  excerpt?: string;
  body?: string;
  category?: string;
  tags?: string[];
  status?: 'draft' | 'published';
  readingTime?: number;
  wordCount?: number;
  readingTime?: number;
}

// Custom components for PortableText
const ptComponents: PortableTextComponents = {
  types: {
    image: ({ value }) => {
      if (!value?.asset?._ref) return null;
      // Build Sanity CDN URL from reference
      const ref = value.asset._ref;
      const [, id, format] = ref.split('-');
      const url = `https://cdn.sanity.io/images/tvi7xjbr/production/${id}.${format}`;
      return (
        <img
          alt={value.alt || ' '}
          loading="lazy"
          src={`${url}?w=800&auto=format`}
          className="rounded-lg my-8 shadow-md" 
        />
      );
    },
  },
  block: {
    h1: ({ children }) => <h1 className="text-4xl font-bold font-serif my-6 text-deep-navy">{children}</h1>,
    h2: ({ children }) => <h2 className="text-3xl font-bold font-serif my-5 text-deep-navy">{children}</h2>,
    h3: ({ children }) => <h3 className="text-2xl font-bold font-serif my-4 text-deep-navy">{children}</h3>,
    blockquote: ({ children }) => <blockquote className="border-l-4 border-warm-gold pl-4 my-6 italic text-slate-gray">{children}</blockquote>,
  },
  marks: {
    link: ({ children, value }) => (
      <a href={value.href} target="_blank" rel="noopener noreferrer" className="text-warm-gold hover:underline">
        {children}
      </a>
    ),
  },
};

const fetchArticle = async (slug: string) => {
  const data = await getPublishedArticle(slug!);
  return data?.article;
};

const Article = () => {
  const { slug } = useParams<{ slug: string }>();

  if (!validateSlug(slug)) {
    return <div className="text-red-500 text-center p-8 bg-off-white">Invalid article slug.</div>;
  }

  const { data: article, isLoading, error } = useQuery<ArticleData, Error>({
    queryKey: ['article', slug],
    queryFn: () => fetchArticle(slug!),
    enabled: !!slug,
  });

  if (isLoading) {
    return <ArticlePageSkeleton />;
  }

  if (error) {
    return <div className="text-red-500 text-center p-8 bg-off-white">Error loading article: {error.message}</div>;
  }

  if (!article) {
    return <div className="text-center p-8 bg-off-white">Article not found.</div>;
  }

  // Build Sanity CDN URL from image reference
  const getImageUrl = (image: ArticleData['mainImage']) => {
    if (!image?.asset?._ref) return null;
    const ref = image.asset._ref;
    const [, id, format] = ref.split('-');
    return `https://cdn.sanity.io/images/tvi7xjbr/production/${id}.${format}`;
  };

  return (
    <div className="min-h-screen flex flex-col bg-off-white text-deep-navy font-sans">
      <Header />
      <main className="flex-grow">
        <article>
          {/* Article Header */}
          <header className="text-center pt-16 pb-12 bg-white">
            <div className="container mx-auto max-w-4xl px-4 pb-8 md:pb-12">
              <div className="flex justify-center gap-2 mb-4">
                {article.categories?.map(cat => (
                  <span key={cat.title} className="text-sm font-sans uppercase text-warm-gold tracking-wider">{cat.title}</span>
                ))}
              </div>
              <h1 className="text-4xl md:text-6xl font-bold font-serif text-deep-navy mb-6">{article.title}</h1>
              <div className="flex flex-col sm:flex-row justify-center items-center gap-4 sm:gap-6 text-slate-gray font-sans mb-6">
                <div className="flex items-center gap-2">
                  {article.author?.image ? (
                    <img src={getImageUrl({ asset: { _ref: article.author.image } })} alt={article.author.name} className="w-10 h-10 rounded-full object-cover flex-shrink-0" />
                  ) : null}
                  <span className="whitespace-nowrap">{article.author?.name || 'Staff Writer'}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Calendar className="w-5 h-5 flex-shrink-0" />
                  <time dateTime={article.publishedAt} className="whitespace-nowrap">
                    {new Date(article.publishedAt).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}
                  </time>
                </div>
              </div>
            </div>
          </header>

          {/* Main Image */}
          {article.mainImage && (
            <div className="container mx-auto my-8 md:my-4 relative z-10 px-4">
                <img src={getImageUrl(article.mainImage)} alt={article.title} className="w-full h-auto object-cover rounded-lg shadow-2xl"/>
            </div>
          )}

          {/* Article Body */}
          <div className="container mx-auto max-w-3xl p-8 pt-16 md:pt-24 leading-relaxed text-lg">
            {article.body ? (
              <PortableText value={article.body} components={ptComponents} />
            ) : article.body ? (
              // Handle plain text body
              <div className="prose prose-lg prose-invert max-w-none">
                <p>{article.body}</p>
              </div>
            ) : (
              <div className="text-center text-slate-gray py-12">
                No content available for this article.
              </div>
            )}
          </div>
        </article>
      </main>
      <Footer />
    </div>
  );
};

export default Article;