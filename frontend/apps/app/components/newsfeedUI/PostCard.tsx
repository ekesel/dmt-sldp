import React, { useState, useEffect } from "react";
import { Edit3, Trash2, MessageCircle } from "lucide-react";
import { Post } from "../../types/newsfeed";
import { useAuth } from "../../context/AuthContext";
import { usePermissions } from "../../hooks/usePermissions";
import ReactionBar from "./ReactionBar";
import CommentSection from "./CommentSection";
import { cn, formatTimestamp, getUserDisplayName } from "@/lib/utils";
import { useComments } from "../../hooks/useComments";
import { useReactions } from "../../hooks/useReactions";
import { getMediaUrl, getFallbackImage } from "@/lib/media";
import { getFileUrl } from "@dmt/api";
import { useSearchParams } from "next/navigation";
import ReactionUsersModal from "./ReactionUsersModal";


const REACTION_EMOJI_MAP: Record<string, string> = {
  like: "👍",
  love: "❤️",
  haha: "😆",
  sad: "😢",
};

const PostCard = ({
  post,
  onEdit,
  onDelete
}: {
  post: Post;
  onEdit?: (post: Post) => void;
  onDelete?: (id: number) => void;
}) => {
  const { user } = useAuth();
  const { isManager } = usePermissions();
  const [isDeleting, setIsDeleting] = useState(false);
  const [showComments, setShowComments] = useState(false);
  const [showReactionsModal, setShowReactionsModal] = useState(false);
  const { reactions, toggleReaction } = useReactions(post.post_id);
  const searchParams = useSearchParams();

  const {
    author,
    title,
    created_at,
    updated_at,
    content,
    media_file: image,
    likes = 0,
    comments: initialComments = 0,
  } = post;

  const authorName = getUserDisplayName(author, "Unknown User");

  const { totalComments } = useComments(post.post_id);
  const displayCommentCount = totalComments || initialComments;

  const isEdited = updated_at && created_at && new Date(updated_at).getTime() - new Date(created_at).getTime() > 1000;
  const [focusTrigger, setFocusTrigger] = useState(0);

  useEffect(() => {
    const handleNotificationFocus = (event: Event) => {
      const customEvent = event as CustomEvent<{ postId?: string | number }>;
      if (customEvent.detail?.postId !== undefined && Number(customEvent.detail.postId) === post.post_id) {
        setFocusTrigger((prev) => prev + 1);
      }
    };

    window.addEventListener("dmt:notification-focus", handleNotificationFocus);
    return () => window.removeEventListener("dmt:notification-focus", handleNotificationFocus);
  }, [post.post_id]);

  useEffect(() => {
    let timeoutId: number | null = null;
    let innerTimeoutId: number | null = null;

    if (typeof window !== "undefined") {
      const openCommentsPostId = searchParams?.get("openComments");
      const targetPostIdStr = searchParams?.get("post_id");
      const targetPostId = targetPostIdStr ? Number(targetPostIdStr) : null;

      if ((openCommentsPostId && Number(openCommentsPostId) === post.post_id) || (targetPostId === post.post_id)) {
        if (openCommentsPostId && Number(openCommentsPostId) === post.post_id) setShowComments(true);

        timeoutId = window.setTimeout(() => {
          const element = document.getElementById(`post-${post.post_id}`);
          if (element) {
            element.scrollIntoView?.({ behavior: "smooth", block: "center" });

            if (targetPostId) {
              element.classList.add('ring-4', 'ring-accent', 'shadow-2xl');
              innerTimeoutId = window.setTimeout(() => {
                element.classList.remove('ring-4', 'ring-accent', 'shadow-2xl');
              }, 3000);
            }
          }
        }, 500); // 500ms delay to ensure it's rendered
      }
    }

    return () => {
      if (timeoutId !== null) {
        window.clearTimeout(timeoutId);
      }
      if (innerTimeoutId !== null) {
        window.clearTimeout(innerTimeoutId);
      }
    };
  }, [post.post_id, searchParams, focusTrigger]);

  return (
    <div
      id={`post-${post.post_id}`}
      className="bg-card border border-border rounded-xl shadow-lg mb-4 overflow-hidden animate-in fade-in slide-in-from-bottom-4 duration-500"
    >
      {/* Post Header */}
      <div className="flex items-start sm:items-center justify-between p-3.5 sm:p-4 gap-2">
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0 flex-1">
          <img
            src={
              author?.avatar_url
                ? getFileUrl(author.avatar_url)
                : "https://images.unsplash.com/photo-1531427186611-ecfd6d936c79?ixlib=rb-1.2.1&auto=format&fit=crop&w=80&q=80"
            }
            alt={authorName}
            className="w-9 h-9 sm:w-10 sm:h-10 rounded-full object-cover border border-border cursor-pointer shrink-0"
          />
          <div className="flex flex-col min-w-0 flex-1">
            <span className="text-foreground font-bold text-xs sm:text-sm hover:underline cursor-pointer truncate">
              {authorName}
            </span>
            <div className="flex items-center flex-wrap gap-1 sm:gap-2 text-muted-foreground text-[11px] sm:text-xs mt-0.5">
              {isEdited ? (
                <span className="italic" title={formatTimestamp(updated_at)}>
                  Edited {formatTimestamp(updated_at)}
                </span>
              ) : (
                <span>{formatTimestamp(created_at)}</span>
              )}
              <span>•</span>
              {post.category && (
                <>
                  <span className={cn(
                    "px-1.5 sm:px-2 py-0.5 rounded-full text-[0.5625rem] sm:text-[0.625rem] font-medium uppercase tracking-wider",
                    post.category.toLowerCase() === 'tech' && "bg-primary/10 text-primary border border-primary/20",
                    post.category.toLowerCase() === 'news' && "bg-accent/10 text-accent border border-accent/20",
                    post.category.toLowerCase() === 'general' && "bg-secondary text-secondary-foreground border border-border",
                    !['tech', 'news', 'general'].includes(post.category.toLowerCase()) && "bg-muted text-muted-foreground border border-border"
                  )}>
                    {post.category}
                  </span>
                  <span>•</span>
                </>
              )}
              <svg className="w-3 h-3 shrink-0" fill="currentColor" viewBox="0 0 20 20">
                <path
                  fillRule="evenodd"
                  d="M10 18a8 8 0 100-16 8 8 0 000 16zM4.332 8.027a6.012 6.012 0 011.912-2.706C6.512 5.73 6.974 6 7.5 6A1.5 1.5 0 019 7.5V8a2 2 0 004 0 2 2 0 012 2v1.5a.5.5 0 00.5.5.5.5 0 00.5-.5V10a5 5 0 00-10 0v.107l-1.668-2.08zM13.828 10.172l-3.656 3.656A2 2 0 0010 16v1a1 1 0 001 1h5.828a2 2 0 001.414-.586l.288-.288A2 2 0 0018 14.718V13a2 2 0 00-2-2h-1a2 2 0 00-1.172.172z"
                  clipRule="evenodd"
                />
              </svg>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {(isManager && user?.id === author?.id) && (
            <div className="flex items-center gap-1 mr-1">
              <button
                onClick={() => onEdit?.(post)}
                className="text-muted-foreground hover:bg-primary/10 hover:text-primary p-1.5 sm:p-2 rounded-full transition-all active:scale-90"
                title="Edit Post"
              >
                <Edit3 className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
              </button>
              <button
                onClick={async () => {
                  if (window.confirm("Are you sure you want to delete this post?")) {
                    setIsDeleting(true);
                    try {
                      await onDelete?.(post.post_id);
                    } finally {
                      setIsDeleting(false);
                    }
                  }
                }}
                disabled={isDeleting}
                className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive p-1.5 sm:p-2 rounded-full transition-all active:scale-90 disabled:opacity-50"
                title="Delete Post"
              >
                {isDeleting ? (
                  <div className="w-3.5 h-3.5 sm:w-4 sm:h-4 border-2 border-destructive border-t-transparent rounded-full animate-spin" />
                ) : (
                  <Trash2 className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                )}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Post Content */}
      <div className="px-3.5 sm:px-4 pb-2.5 sm:pb-3 space-y-1.5 sm:space-y-2">
        <h2 className="text-base sm:text-lg font-bold text-foreground leading-snug break-words">
          {title || "No Title Available"}
        </h2>
        <div className="max-h-60 sm:max-h-72 overflow-y-auto post-scrollbar pr-1">
          <p className="text-foreground text-xs sm:text-[0.9375rem] leading-relaxed break-words whitespace-pre-wrap">{content}</p>
        </div>
      </div>

      {image && (
        <div className="relative group cursor-pointer border-t border-b border-border/50 bg-muted/30 max-h-[300px] sm:max-h-[400px] overflow-y-auto overflow-x-hidden post-scrollbar">
          <img
            src={getMediaUrl(image)}
            alt="post media"
            className="w-full h-auto object-contain transition-transform duration-700 group-hover:scale-[1.01]"
            onError={(e) => {
              const target = e.target as HTMLImageElement;
              target.src = getFallbackImage();
            }}
          />
        </div>
      )}

      {/* Post Footer Stats */}
      <div className="px-3.5 sm:px-4 py-2 sm:py-2.5 flex items-center justify-between text-muted-foreground text-xs sm:text-sm border-b border-border/50">
        <div 
          className="flex items-center gap-1 group cursor-pointer"
          onClick={() => setShowReactionsModal(true)}
        >
          {(() => {
            const postReactions = reactions[post.post_id];
            const total = postReactions?.total_reactions || 0;

            const activeReactionTypes = postReactions?.types
              ? Object.entries(postReactions.types)
                  .filter(([_, count]) => count > 0)
                  .map(([type]) => type)
              : [];

            return (
              <div className="flex items-center gap-1">
                {total > 0 && (
                  <div className="flex items-center gap-0.5 mr-1">
                    {activeReactionTypes.map((type) => (
                      <span key={type} className="text-xs sm:text-sm select-none">
                        {REACTION_EMOJI_MAP[type] || ""}
                      </span>
                    ))}
                  </div>
                )}
                <span className="group-hover:underline">{total}</span>
              </div>
            );
          })()}
        </div>
        <div className="flex gap-3">
          <span 
            className="hover:underline cursor-pointer"
            onClick={() => setShowComments(!showComments)}
          >
            {displayCommentCount} comments
          </span>
        </div>
      </div>

      {/* Post Actions & Reactions */}
      <div className="flex flex-col border-t border-border/50">
        <div className="flex items-center px-1 py-1 gap-1">
          <div className="flex-1 min-w-0">
            <ReactionBar
              postId={post.post_id}
              summary={reactions[post.post_id]}
              toggleReaction={toggleReaction}
            />
          </div>
          <button
            onClick={() => setShowComments(!showComments)}
            className={cn(
              "flex items-center justify-center gap-1.5 sm:gap-2 py-2 sm:py-3 px-3 sm:px-6 text-muted-foreground font-semibold hover:bg-muted rounded-xl transition-all active:scale-95 shrink-0 cursor-pointer",
              showComments && "text-primary bg-primary/5"
            )}
          >
            <MessageCircle className="w-4 h-4 sm:w-5 sm:h-5 shrink-0" />
            <span className="text-xs sm:text-sm">Comment</span>
          </button>
        </div>

        {/* Comment Section (Collapsible) */}
        {showComments && (
          <CommentSection postId={post.post_id} postAuthor={post.author} />
        )}
      </div>

      <ReactionUsersModal
        isOpen={showReactionsModal}
        onClose={() => setShowReactionsModal(false)}
        reactions={reactions[post.post_id]?.reactions || []}
      />
    </div>
  );
};

export default PostCard;
