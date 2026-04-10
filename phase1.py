from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.output_parsers import StrOutputParser

from pydantic import BaseModel, Field
from typing import TypedDict, List, Annotated
from pathlib import Path
import operator

from langgraph.graph import StateGraph, START, END
from langgraph.types import Send
from dotenv import load_dotenv

load_dotenv()


llm = ChatOpenAI(model='gpt-4o-mini')


# Orchestrator

# Task Object
class Task(BaseModel):
    id : int
    title : str
    brief : str = Field(description='what needs to cover to create a blog for {title}')

# Planner Object
class Plan(BaseModel):
    blog_title : str = Field(description="blog title should not have more than 4 words")
    tasks : List[Task]


# State
class State(StateGraph):
    topic : str
    plan : str
    sections : Annotated[List[str], operator.add]
    final : str


def orchestrator(state : State) -> dict:
    plan = llm.with_structured_output(Plan).invoke(
        [
            SystemMessage(
                content=("Create a blog plan with 5-7 sections on the following topic")
            ),
            HumanMessage(
                content=f"Topic : {state['topic']}"
            )
        ]    
    )

    return {"plan":plan}


def fanout(state:State):
    return [Send('worker',{"task":task, "topic": state["topic"], "plan":state["plan"]})
            for task in state["plan"].tasks    
        ]


def worker(payload: dict) -> dict:

    task = payload["task"]
    topic = payload["topic"]
    plan = payload["plan"]

    blog_title = plan.blog_title

    section = llm.invoke(
        [
            SystemMessage(content='Write one clean markdown section'),
            HumanMessage(
                content=(
                    f"Blog : {blog_title}\n"
                    f"Topic : {topic}\n"
                    f"Section : {task.title}\n"
                    f"Brief : {task.brief}\n"
                    "Return only the section content in the markdown"
                )
            )
        ]
    ).content.strip()


    return {"sections" : [section]}

def reducer(state:State) -> dict:

    title = state["plan"].blog_title
    body = "\n\n".join(state["sections"]).strip()

    final_md = f"# {title}\n\n{body}\n"

    file_name = title.lower().replace(" ", "_") + ".md"
    output_path = Path(file_name)
    output_path.write_text(final_md, encoding="utf-8")

    return {"final" : final_md}


# graph
graph = StateGraph(State)

# node
graph.add_node("orchestrator", orchestrator)
graph.add_node("worker", worker)
graph.add_node("reducer", reducer)

# edges
graph.add_edge(START,"orchestrator")
graph.add_conditional_edges("orchestrator", fanout, "worker")
graph.add_edge("worker", "reducer")
graph.add_edge("reducer", END)


# compilation
app = graph.compile()

blog = app.invoke({"topic" : "write a blog on what AI is capable of now", "sections":[]})