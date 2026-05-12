import os
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
from dotenv import load_dotenv
from sse_starlette.sse import EventSourceResponse
import json
import asyncio
import statistics

load_dotenv()

app = FastAPI(title="Micro IG Scout API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

HIKER_API_KEY = os.getenv("HIKER_API_KEY")
HIKER_BASE_URL = "https://api.hikerapi.com/v1"

if not HIKER_API_KEY:
    raise RuntimeError("HIKER_API_KEY not found in environment variables")

class SearchRequest(BaseModel):
    mode: str  # "hashtag" or "account"
    seed: str
    min_followers: int = 10000
    max_followers: int = 100000

class Creator(BaseModel):
    username: str
    full_name: str
    followers: int
    avg_likes: int
    avg_comments: int
    engagement_rate: float
    label: str
    profile_pic_url: Optional[str] = None

@app.get("/balance")
async def get_balance():
    headers = {"x-access-key": HIKER_API_KEY}
    async with httpx.AsyncClient(timeout=10.0) as client:
        # Note: sys/balance is at the root, not under /v1 usually
        response = await client.get("https://api.hikerapi.com/sys/balance", headers=headers)
        if response.status_code != 200:
            return {"amount": 0, "currency": "USD"}
        return response.json()

@app.get("/")
async def root():
    return {"status": "ok", "message": "Micro IG Scout API is running"}

async def fetch_hiker(endpoint: str, params: dict = None):
    headers = {"x-access-key": HIKER_API_KEY}
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(f"{HIKER_BASE_URL}/{endpoint}", headers=headers, params=params)
        if response.status_code != 200:
            print(f"HikerAPI Error: {response.status_code} - {response.text}")
            return None
        return response.json()

def calculate_authenticity(comments_list: List[dict]) -> float:
    if not comments_list:
        return 0.0
    
    generic_phrases = {"nice", "cool", "amazing", "wow", "love it", "great", "🔥", "😍", "🙌", "❤️", "👏", "good"}
    generic_count = 0
    total = len(comments_list)
    
    for comment in comments_list:
        text = comment.get("text", "").lower().strip()
        # Check for short comments or emoji-only
        if len(text) < 4 or text in generic_phrases:
            generic_count += 1
            
    return generic_count / total

@app.post("/search")
async def search_creators(req: SearchRequest):
    async def event_generator():
        found_creators = []
        processed_usernames = set()
        page_token = None
        scanned_media_count = 0
        while len(found_creators) < 10:
            new_candidates = []
            
            if req.mode == "hashtag":
                # Discovery Phase
                params = {"name": req.seed}
                if page_token: params["page_token"] = page_token
                
                media_data = await fetch_hiker("../v2/hashtag/medias/recent", params)
                if not media_data: break
                
                # Check for same page token to prevent infinite loops
                prev_token = page_token
                
                items = []
                def extract_media(obj):
                    if isinstance(obj, dict):
                        if "media" in obj and isinstance(obj["media"], dict):
                            items.append(obj["media"])
                        elif "strong_id__" in obj and "user" in obj:
                            items.append(obj)
                        for v in obj.values(): extract_media(v)
                    elif isinstance(obj, list):
                        for item in obj: extract_media(item)
                
                if isinstance(media_data, dict) and "response" in media_data:
                    resp = media_data["response"]
                    extract_media(resp)
                    
                    # Recursive search for pagination token anywhere in the response
                    def find_token(obj):
                        if isinstance(obj, dict):
                            for k, v in obj.items():
                                if k in ["next_page_token", "next_max_id", "next_cursor", "cursor", "max_id", "end_cursor"]:
                                    if v and isinstance(v, (str, int)): return str(v)
                                token = find_token(v)
                                if token: return token
                        elif isinstance(obj, list):
                            for item in obj:
                                token = find_token(item)
                                if token: return token
                        return None
                    
                    page_token = find_token(resp)
                
                for item in items:
                    username = item.get("user", {}).get("username")
                    if username and username not in processed_usernames:
                        new_candidates.append(username)
                        processed_usernames.add(username)
                
                scanned_media_count += len(items)
                # Safety exit: if no token found OR we hit the same token OR we've scanned 5000 posts
                if not page_token or page_token == prev_token or scanned_media_count > 5000: break
                


            elif req.mode == "account":
                # Recursive Niche Crawler
                if not hasattr(event_generator, "account_queue"):
                    profile = None
                    
                    # Phase 1: Low-Level ID Lookup
                    try:
                        id_data = await fetch_hiker("user/id/by/username", {"username": req.seed})
                        if id_data:
                            profile = await fetch_hiker("user/by/id", {"user_id": str(id_data)})
                            if profile: print(f"DEBUG: Found {req.seed} via Phase 1 (ID Lookup)")
                    except: pass

                    # Phase 2: High-Reliability V2 Lookup
                    if not profile:
                        user_data = await fetch_hiker("../v2/user/by/username", {"username": req.seed})
                        if user_data and "response" in user_data:
                            profile = user_data["response"]
                            if profile: print(f"DEBUG: Found {req.seed} via Phase 2 (V2 Lookup)")
                    
                    # Phase 3: Exact Search Match
                    if not profile:
                        search_results = await fetch_hiker("user/search", {"query": req.seed})
                        if search_results and isinstance(search_results, list):
                            profile = next((u for u in search_results if u.get("username") == req.seed), None)
                            if profile: print(f"DEBUG: Found {req.seed} via Phase 3 (Exact Search)")
                    
                    # Phase 4: Lenient Global Search (Last Resort)
                    if not profile:
                        search_results = await fetch_hiker("user/search", {"query": req.seed.replace(".", " ").replace("_", " ")})
                        if search_results and isinstance(search_results, list):
                            profile = search_results[0] # Take most relevant
                            if profile: print(f"DEBUG: Found {req.seed} via Phase 4 (Lenient Search)")
                    
                    if not profile:
                        yield json.dumps({"type": "error", "message": f"Could not find Instagram account: {req.seed}. Try another handle or use Hashtag mode."})
                        return
                    
                    pk = profile.get("pk")
                    event_generator.account_queue = [pk]
                    event_generator.visited_pks = {pk}

                if not event_generator.account_queue:
                    if len(found_creators) == 0:
                        # Fallback: Extract hashtags from user's own posts and pivot
                        media_data = await fetch_hiker("user/medias", {"user_id": event_generator.visited_pks.copy().pop(), "count": 10})
                        tags = set()
                        if media_data:
                            m_list = media_data.get("response", []) if isinstance(media_data, dict) else media_data
                            for m in m_list:
                                caption = m.get("caption_text", "")
                                for word in caption.split():
                                    if word.startswith("#"): tags.add(word.replace("#", ""))
                        
                        if tags:
                            pivot_tag = list(tags)[0]
                            yield json.dumps({"type": "error", "message": f"No direct lookalikes found. Pivoting to community hashtag #{pivot_tag}..."})
                            req.mode = "hashtag"
                            req.seed = pivot_tag
                            continue
                        else:
                            # Level 3: Follower Network discovery
                            # We can't easily get followers without a dedicated endpoint, but we can try 'Suggested'
                            suggested = await fetch_hiker("../v2/user/suggestions", {"user_id": event_generator.visited_pks.copy().pop()})
                            if suggested and "response" in suggested:
                                users = suggested["response"]
                                for u in users:
                                    uname = u.get("username")
                                    if uname and uname not in processed_usernames:
                                        new_candidates.append(uname)
                                        processed_usernames.add(uname)
                                if new_candidates:
                                    yield json.dumps({"type": "error", "message": f"No lookalikes found. Exploring {req.seed}'s wider community..."})
                                    continue
                            
                            yield json.dumps({"type": "error", "message": f"Instagram has no recommendations for {req.seed}. Try a hashtag instead."})
                            return 

                current_pk = event_generator.account_queue.pop(0)
                similar_data = await fetch_hiker("../v2/user/similar", {"user_id": current_pk})
                
                if similar_data and "response" in similar_data:
                    users = similar_data["response"]
                    for u in users:
                        uname = u.get("username")
                        upk = u.get("pk")
                        if uname and uname not in processed_usernames:
                            new_candidates.append(uname)
                            processed_usernames.add(uname)
                            if upk and upk not in event_generator.visited_pks:
                                event_generator.account_queue.append(upk)
                                event_generator.visited_pks.add(upk)
                
                scanned_media_count += 1 
                if scanned_media_count > 20: 
                    page_token = "done"
            
            if not new_candidates:
                if not page_token or page_token == "done": break
                continue

            semaphore = asyncio.Semaphore(10)
            
            async def process_candidate(username):
                if len(found_creators) >= 10: return
                
                async with semaphore:
                    profile = await fetch_hiker("user/by/username", {"username": username})
                    if not profile or "follower_count" not in profile: return
                    
                    followers = profile.get("follower_count", 0)
                    if followers < req.min_followers or followers > req.max_followers:
                        return
                    
                    if followers == 0: return
                    
                    pk = profile.get("pk")
                    media_data = await fetch_hiker("user/medias", {"user_id": pk, "count": 10})
                    if not media_data: return
                    
                    media_list = media_data.get("response", []) if isinstance(media_data, dict) else media_data
                    if not media_list or len(media_list) == 0: return
                    
                    likes = [m.get("like_count", 0) for m in media_list if isinstance(m, dict)]
                    comments_counts = [m.get("comment_count", 0) for m in media_list if isinstance(m, dict)]
                    avg_likes = int(statistics.mean(likes)) if likes else 0
                    avg_comments = int(statistics.mean(comments_counts)) if comments_counts else 0
                    engagement_rate = (avg_likes + avg_comments) / followers if followers > 0 else 0
                    
                    total_generic_ratio = 0.0
                    scanned_posts = 0
                    for i in range(min(3, len(media_list))):
                        comments_data = await fetch_hiker("media/comments", {"id": media_list[i].get("id"), "count": 20})
                        if comments_data:
                            clist = comments_data.get("response", []) if isinstance(comments_data, dict) else comments_data
                            total_generic_ratio += calculate_authenticity(clist)
                            scanned_posts += 1
                    
                    avg_generic_ratio = total_generic_ratio / scanned_posts if scanned_posts > 0 else 0.0
                    
                    label = "Looks natural"
                    if engagement_rate < 0.005: label = "Low engagement"
                    elif avg_generic_ratio > 0.45: label = "Looks low-quality"
                    elif engagement_rate > 0.25 and avg_generic_ratio > 0.3: label = "Check manually"
                    
                    creator = Creator(
                        username=username,
                        full_name=profile.get("full_name", "Anonymous"),
                        followers=followers,
                        avg_likes=avg_likes,
                        avg_comments=avg_comments,
                        engagement_rate=round(engagement_rate * 100, 2),
                        label=label,
                        profile_pic_url=profile.get("profile_pic_url")
                    )
                    
                    if creator.username and creator.followers >= req.min_followers:
                        found_creators.append(creator)
                        return creator
                    return None

            tasks = [process_candidate(u) for u in new_candidates]
            for task in asyncio.as_completed(tasks):
                creator = await task
                if creator:
                    yield json.dumps({"type": "creator", "data": creator.dict()})
                    if len(found_creators) >= 10:
                        break
            
            if not page_token: break

        yield json.dumps({"type": "done", "count": len(found_creators)})

    return EventSourceResponse(event_generator())

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
