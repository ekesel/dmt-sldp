import React, { useState } from 'react';
import { Comment, User, getFileUrl } from '@dmt/api';
import { Author } from '../../types/newsfeed';
import { Edit2, Trash2, Reply, Check, X, Loader2 } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { users } from '@dmt/api';
import { cn, formatTimestamp, getUserDisplayName } from "@/lib/utils";
import { useEffect } from 'react';
import { toast } from 'react-hot-toast';


// Cache promise to prevent N+1 API calls for users
let usersPromise: Promise<Record<number, User>> | null = null;

const fetchAllUsers = (): Promise<Record<number, User>> => {
  if (!usersPromise) {
    usersPromise = users.list()
      .then(userList => {
        const map: Record<number, User> = {};
        if (Array.isArray(userList)) {
          userList.forEach(u => {
            if (u && u.id) {
              map[Number(u.id)] = u;
            }
          });
        }
        return map;
      })
      .catch(err => {
        usersPromise = null;
        throw err;
      });
  }
  return usersPromise;
};

interface CommentItemProps {
  comment: Comment;
  postAuthor?: User | Author | null;
  depth?: number;
  onUpdate: (id: number, text: string) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
  onReply: (text: string, parentId: number) => Promise<void>;
}

const CommentItem: React.FC<CommentItemProps> = ({
  comment,
  postAuthor,
  depth = 0,
  onUpdate,
  onDelete,
  onReply
}) => {
  const { user: currentUser } = useAuth();
  const [isEditing, setIsEditing] = useState(false);
  const [editText, setEditText] = useState(comment.comment_text);
  const [isReplying, setIsReplying] = useState(false);
  const [replyText, setReplyText] = useState("");
  const [isDeleting, setIsDeleting] = useState(false);

  const commentUserId = typeof comment.user === 'object' ? comment.user.id : comment.user;
  const isCommentOwner = currentUser?.id === commentUserId;
  const isPostAuthor = currentUser && postAuthor && currentUser.id === postAuthor.id;
  const canDelete = isCommentOwner || isPostAuthor;
  const isAuthor = isCommentOwner; // Keep for edit permission check

  const [resolvedUser, setResolvedUser] = useState<{ username: string; avatar_url: string } | null>(null);

  useEffect(() => {
    let isMounted = true;
    if (typeof comment.user === 'number' || typeof comment.user === 'string') {
      fetchAllUsers()
        .then((userMap) => {
          const u = userMap[Number(commentUserId)];
          if (isMounted && u) {
            setResolvedUser({
              username: getUserDisplayName(u, `User #${commentUserId}`),
              avatar_url: u.avatar_url || u.profile_picture || ''
            });
          }
        })
        .catch(err => console.error("Failed to fetch comment user details", err));
    }
    return () => { isMounted = false; };
  }, [comment.user, commentUserId]);

  const handleUpdate = async () => {
    if (!editText.trim()) {
      toast.error("Comment cannot be empty");
      return;
    }
    if (editText.trim() === comment.comment_text) {
      setIsEditing(false);
      return;
    }
    await onUpdate(comment.comment_id, editText);
    setIsEditing(false);
  };

  const handleReply = async () => {
    if (!replyText.trim()) return;
    await onReply(replyText, comment.comment_id);
    setReplyText("");
    setIsReplying(false);
  };

  // Determine which user data to show
  let displayUser = {
    username: "Unknown User",
    avatar_url: "https://images.unsplash.com/photo-1531427186611-ecfd6d936c79?ixlib=rb-1.2.1&auto=format&fit=crop&w=80&q=80"
  };

  if (resolvedUser) {
    displayUser = {
      username: resolvedUser.username || displayUser.username,
      avatar_url: resolvedUser.avatar_url || displayUser.avatar_url
    };
  } else if (typeof comment.user === 'object' && comment.user) {
    const userObj = comment.user as { username?: string; avatar_url?: string; first_name?: string; last_name?: string };
    displayUser = {
      username: getUserDisplayName(userObj, displayUser.username),
      avatar_url: userObj.avatar_url || displayUser.avatar_url
    };
  } else if (comment.user_name) {
    displayUser = {
      username: comment.user_name,
      avatar_url: comment.user_avatar || displayUser.avatar_url
    };
  } else if (comment.user) {
    displayUser.username = `User #${commentUserId}`;
  }

  // If IDs match with current session or post author, we might have fresher data
  if (currentUser && commentUserId === currentUser.id) {
    displayUser = {
      username: getUserDisplayName(currentUser, displayUser.username),
      avatar_url: currentUser.avatar_url || displayUser.avatar_url
    };
  } else if (postAuthor && commentUserId === postAuthor.id) {
    displayUser = {
      username: getUserDisplayName(postAuthor, displayUser.username),
      avatar_url: postAuthor.avatar_url || displayUser.avatar_url
    };
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-1.5 sm:gap-2 mt-3 sm:mt-4 w-full min-w-0",
        depth > 0 && cn(
          "border-l border-border/50",
          depth === 1 ? "ml-2 sm:ml-4 pl-2 sm:pl-3" : "ml-1 sm:ml-2 pl-1.5 sm:pl-2"
        )
      )}
    >
      <div className="flex items-start gap-2 sm:gap-3 w-full min-w-0">
        <img
          src={getFileUrl(displayUser.avatar_url)}
          alt={displayUser.username}
          className="w-7 h-7 sm:w-8 sm:h-8 rounded-full border border-border shrink-0 mt-0.5"
        />
        <div className="flex-1 min-w-0 bg-muted/30 rounded-xl sm:rounded-2xl p-2.5 sm:p-3 overflow-hidden break-words">
          <div className="flex items-baseline justify-between gap-1.5 sm:gap-2 mb-1 flex-wrap">
            <span className="text-xs sm:text-sm font-bold text-foreground break-words [overflow-wrap:anywhere] [word-break:break-word] leading-tight min-w-0">
              {displayUser.username}
            </span>
            <span className="text-[10px] sm:text-[0.625rem] text-muted-foreground shrink-0 leading-tight">
              {comment.is_updated ? (
                <>
                  Edited • {formatTimestamp(comment.updated_at, 'Just now', false)}
                </>
              ) : (
                formatTimestamp(comment.created_at, 'Just now', false)
              )}
            </span>
          </div>

          {isEditing ? (
            <div className="flex flex-col gap-2 w-full min-w-0">
              <textarea
                value={editText}
                onChange={(e) => setEditText(e.target.value)}
                className="w-full bg-background border border-border rounded-lg p-2 text-xs sm:text-sm focus:outline-none focus:ring-1 focus:ring-primary break-words [overflow-wrap:anywhere] resize-none"
                rows={2}
              />
              <div className="flex items-center gap-2 justify-end">
                <button onClick={() => setIsEditing(false)} className="p-1 hover:bg-muted rounded text-muted-foreground cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
                <button
                  onClick={handleUpdate}
                  disabled={!editText.trim()}
                  className="p-1 hover:bg-primary/20 hover:text-primary rounded text-primary cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <Check className="w-4 h-4" />
                </button>
              </div>
            </div>
          ) : (
            <p className="text-xs sm:text-sm text-foreground leading-relaxed break-words [overflow-wrap:anywhere] [word-break:break-word] whitespace-pre-wrap">
              {comment.comment_text}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center flex-wrap gap-2.5 sm:gap-4 ml-8 sm:ml-11 text-[11px] sm:text-xs text-muted-foreground">
        <button
          onClick={() => setIsReplying(!isReplying)}
          className="hover:underline flex items-center gap-1 transition-colors cursor-pointer shrink-0"
        >
          <Reply className="w-3 h-3" /> Reply
        </button>

        {canDelete && (
          <>
            {isAuthor && (
              <button
                onClick={() => setIsEditing(true)}
                disabled={isDeleting}
                className="hover:text-primary flex items-center gap-1 transition-colors disabled:opacity-50 cursor-pointer shrink-0"
              >
                <Edit2 className="w-3 h-3" /> Edit
              </button>
            )}
            <button
              onClick={async () => {
                if (!comment.comment_id) return;
                if (window.confirm("Are you sure you want to delete this comment?")) {
                  setIsDeleting(true);
                  try {
                    await onDelete(comment.comment_id);
                  } finally {
                    setIsDeleting(false);
                  }
                }
              }}
              disabled={isDeleting}
              className="hover:text-destructive flex items-center gap-1 transition-colors disabled:opacity-50 cursor-pointer shrink-0"
            >
              {isDeleting ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : (
                <Trash2 className="w-3 h-3" />
              )}
              {isDeleting ? "Deleting..." : "Delete"}
            </button>
          </>
        )}
      </div>

      {isReplying && (
        <div className="flex items-center gap-1.5 sm:gap-2 ml-7 sm:ml-11 mt-1.5 sm:mt-2 min-w-0 max-w-full">
          <input
            autoFocus
            value={replyText}
            onChange={(e) => setReplyText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleReply()}
            placeholder="Write a reply..."
            className="flex-1 bg-muted/50 border-none rounded-full px-3 sm:px-4 py-1 sm:py-1.5 text-xs focus:ring-1 focus:ring-primary min-w-0"
          />
          <button
            disabled={!replyText.trim()}
            onClick={handleReply}
            className="p-1.5 sm:p-2 text-primary hover:bg-primary/10 rounded-full disabled:opacity-50 shrink-0 cursor-pointer"
          >
            <Check className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
          </button>
          <button
            onClick={() => setIsReplying(false)}
            className="p-1.5 sm:p-2 text-muted-foreground hover:bg-muted rounded-full shrink-0 cursor-pointer"
          >
            <X className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
          </button>
        </div>
      )}

      {comment.replies && comment.replies.length > 0 && (
        <div className="flex flex-col w-full min-w-0">
          {comment.replies.map((reply, idx) => (
            <CommentItem
              key={reply.comment_id || `reply-${idx}`}
              comment={reply}
              postAuthor={postAuthor}
              depth={depth + 1}
              onUpdate={onUpdate}
              onDelete={onDelete}
              onReply={onReply}
            />
          ))}
        </div>
      )}
    </div>
  );
};

export default CommentItem;
