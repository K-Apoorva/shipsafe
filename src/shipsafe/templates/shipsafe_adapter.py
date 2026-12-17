"""Connects your agent to ShipSafe.

ShipSafe calls `run` once for every test question and scores what it returns. Change the
marked lines to call your own agent. Anything that loads slowly, such as a model client,
belongs in __init__, which runs once.
"""

from shipsafe.adapter import AgentResult


class MyAgent:
    def __init__(self):
        # Change this: set up your agent here, for example
        # from my_project.agent import SupportAgent
        # self.agent = SupportAgent()
        raise NotImplementedError("Connect your agent in shipsafe_adapter.py, then run `shipsafe eval` again.")

    def run(self, question, extra_passages):
        # Change this: ask your agent the question.
        reply = self.agent.ask(question)

        return AgentResult(
            answer=reply.text,
            # Set any of these that your agent can tell you. All are optional.
            # refused=reply.said_it_does_not_know,  # for questions it should not answer
            # asked_back=reply.asked_a_question,     # for vague questions
            # items=reply.chosen_items,              # if it answers with a list, such as products
            # cost_usd=reply.cost,                   # None if you don't know
            # failed=reply.had_an_error,             # a crash is never a right answer
        )


build = MyAgent
