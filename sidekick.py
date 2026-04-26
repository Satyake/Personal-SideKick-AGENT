from typing import Annotated, Optional
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from dotenv import load_dotenv
from langgraph.prebuilt import ToolNode
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from typing import Any, Dict
from pydantic import BaseModel, Field

from Sidekick.sidekick_tools import playwright_tools, other_tools

import uuid
import asyncio
from datetime import datetime

load_dotenv()

class State(TypedDict):
    messages: Annotated[list , add_messages]
    success_criteria: str
    feedback_on_work: Optional[str]
    success_criteria_met: bool
    user_input_needed: bool

class EvaluatorOutput(BaseModel):
    feedback : str
    """ Feedback ont he assistants response"""
    success_criteria_met: bool
    """ whether the success criteria is met"""
    user_input_needed: bool
    """ True if more input is needed from the user or clarifications"""

class Sidekick:
    def __init__(self):
        self.worker_llm_with_tools=None
        self.evaluator_llm_with_output=None
        self.tools=None
        self.llm_with_tools=None
        self.graph=None
        self.sidekick_id=str(uuid.uuid4())
        self.memory=MemorySaver()
        self.browser=None
        self.playwright=None
    async def setup(self):
        self.tools, self.browser, self.playwright=await playwright_tools()
        self.tools+=await other_tools()
        worker_llm=ChatOpenAI(model="gpt-5.5")
        self.worker_llm_with_tools=worker_llm.bind_tools(self.tools)
        evaluator_llm=ChatOpenAI(model="gpt-5.4")
        self.evaluator_llm_with_output=evaluator_llm.with_structured_output(EvaluatorOutput)
        await self.build_graph()

    def worker(self, state: State):
        system_message=f""" 
        you are a helpfull assistant that can use tools to complete task
        you keep working on a task untill either you have a quesstion or
        clarification for the user, or the success criteria is met.
        you have many tools to help you, including tools to browse the internet, 
        navigate and retrieve web pages, you have a tool to run python code, 
        but note that y ou would need to include a print() statement if you wanted to 
        receive the output. The current date and time is {datetime.now().strftime("%Y-%m-%d")}

        This is the success criteria:
        {state['success_criteria']}
        you should reply with a question for the user about this assignment, or with your final response
        if you have a question for the user, you need to reply clearly by clearly stating your question.
        If you have finished, reply with the final answer and dont ask a question:
        simply reply with the answer.

        """
        if state.get("feedback_on_work"):
            system_message+=f""" Previously you thought you completed the assignment, but your 
            reply was rejected because the success criteria was not met. Here is the feedback on why this was 
            rejected  {state['feedback_on_work']} with this feedback please continue the assignment, 
            ensuring that you meet the success criteria of the question for the user.
            """
        found_system_message=False
        messages=state['messages']
        for message in messages:
            if isinstance(message, SystemMessage):
                message.content=system_message
                found_system_message=True
        if not found_system_message:
            messages=[SystemMessage(content=system_message)]+messages
        response=self.worker_llm_with_tools.invoke(messages)
        return {"messages":[response]}  
    def worker_router(self, state):
        last_message=state['messages'][-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "tools"
        else:
            return "evaluator"


    def evaluator(self, state:State):
        last_response=state['messages'][-1].content
        system_message=f"""   
        you are an evaluator that determines if a task has been completed successfully by an assistant
        Assess the assistants last response based on the given criteria. respond with your feedback and with 
        your decision on whether the success criteria and whether more input is needed from the user
        """
        user_message = f"""You are evaluating a conversation between the User and Assistant. 
        You decide what action to take based on the last response.
        The entire conversation with the assistant, with the user's original request and all replies, is:
        {state["messages"]} 
        The success criteria for this assignment is :
        {state['success_criteria']} and the final response from the assistant you are evaluating is :
        {last_response}

        Respond with your feedback, and decide if the success criteria is met by this response.
        Also decide if more user input is required,
        either because the assistant has a question, needs clarification,
        or seems to be stuck and unable to answer without help.

        The assistant has access to a tool to write files. if the assistant says they have written a file
        then you can assume they have done so. Overall you should give the assistant the benefit of the doubt
        if they have done something. But you should reject if you feel that more work is needed

        """
        if state['feedback_on_work']:
             user_message += f"""Also, note that in a prior attempt from the Assistant, 
            you provided this feedback: {state["feedback_on_work"]}
            If you're seeing the Assistant repeating the same mistakes, 
            then consider responding that 
            user input is required."""
        evaluator_messages=[SystemMessage(content=system_message), HumanMessage(content=user_message)]
        eval_result=self.evaluator_llm_with_output.invoke(evaluator_messages)
        new_state={
        "messages": [{"role":"assistant", "content": f"Evaluator feedback on this answer: {eval_result.feedback}"}],
        "feedback_on_work": eval_result.feedback,
        "success_criteria_met": eval_result.success_criteria_met,
        "user_input_needed": eval_result.user_input_needed

        }
        return new_state

    def route_based_on_evaluation(self, state:State):
        if state['success_criteria_met'] or state['user_input_needed']:
            return "END"
        else: 
            return "worker"

    async def build_graph(self):
        #graph builder
        graph_builder=StateGraph(State)
        #add_nodes
        graph_builder.add_node("worker", self.worker)
        graph_builder.add_node("tools", ToolNode(self.tools))
        graph_builder.add_node("evaluator", self.evaluator)

        #add edges

        graph_builder.add_conditional_edges("worker", self.worker_router, {"tools":"tools","evaluator":"evaluator"})
        graph_builder.add_edge("tools",'worker')
        graph_builder.add_conditional_edges("evaluator",self.route_based_on_evaluation, {"worker":"worker","END":END})
        graph_builder.add_edge(START,"worker")

        #compile
        self.graph=graph_builder.compile(checkpointer=self.memory)

    async def run_superstep(self, message, success_criteria, history):
        config = {
            "configurable": {
                "thread_id": self.sidekick_id
            }
        }

        state = {
            "messages": [HumanMessage(content=message)],
            "success_criteria": success_criteria or "The answer should be clear and accurate",
            "feedback_on_work": None,
            "success_criteria_met": False,
            "user_input_needed": False,
        }

        result = await self.graph.ainvoke(state, config=config)
        user={"role":"user","content":message}
        reply={"role":"assistant", "content": result["messages"][-2].content}
        feedback={"role":"assistant","content":result["messages"][-1].content}
        return (history or []) +[user, reply, feedback]
    def cleanup(self):
        if self.browser:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.browser.close())
                if self.playwright:
                    loop.create_task(self.playwright.stop())
            except RuntimeError:
                # If no loop is running, do a direct run
                asyncio.run(self.browser.close())
                if self.playwright:
                    asyncio.run(self.playwright.stop())











