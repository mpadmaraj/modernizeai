---
name: python-fastapi-migration
description: Migrate Python web applications to FastAPI with async patterns
tags: [python, fastapi, flask, django, developer]
---

## Procedure

1. **Analyze the existing codebase**
   - Identify the current framework (Flask, Django, etc.)
   - Map all routes and their handlers
   - List all database models and ORM usage

2. **Set up FastAPI project structure**
   - Create `main.py` with FastAPI app
   - Organize routes into routers
   - Set up dependency injection

3. **Convert routes to FastAPI**
   - Replace route decorators with FastAPI equivalents
   - Add Pydantic models for request/response validation
   - Use path/query parameters with type hints

4. **Migrate to async patterns**
   - Convert sync functions to async where beneficial
   - Use async database drivers (asyncpg, etc.)
   - Add proper async context managers

5. **Update database layer**
   - Migrate to SQLAlchemy 2.0 async patterns
   - Create Pydantic schemas for serialization
   - Use dependency injection for sessions

6. **Add proper type hints**
   - Add type annotations to all functions
   - Enable strict mypy checking
   - Document with OpenAPI docstrings

## Examples

### Example 1

**Before (Flask):**
```python
from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route('/users/<int:user_id>', methods=['GET'])
def get_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": "Not found"}), 404
    return jsonify(user.to_dict())
```

**After (FastAPI):**
```python
from fastapi import FastAPI, HTTPException
from typing import Annotated
from pydantic import BaseModel

app = FastAPI()

class UserResponse(BaseModel):
    id: int
    name: str
    email: str

@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(user_id: int) -> UserResponse:
    user = await User.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Not found")
    return UserResponse.model_validate(user)
```

### Example 2

**Before (Django View):**
```python
from django.http import JsonResponse
from django.views import View

class OrderListView(View):
    def get(self, request):
        orders = Order.objects.filter(user=request.user)
        return JsonResponse([o.to_dict() for o in orders], safe=False)
```

**After (FastAPI with Dependencies):**
```python
from fastapi import APIRouter, Depends
from typing import Annotated

router = APIRouter(prefix="/orders", tags=["orders"])

@router.get("/", response_model=list[OrderResponse])
async def list_orders(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[OrderResponse]:
    orders = await db.execute(
        select(Order).where(Order.user_id == user.id)
    )
    return [OrderResponse.model_validate(o) for o in orders.scalars()]
```
