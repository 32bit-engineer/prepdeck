import functools
import logging


class APIError(Exception):
    """Custom exception for API error handling."""

    def __init__(self, message, status_code=None, details=None):
        if details:
            super().__init__(f"{message} - Details: {details}")
        else:
            super().__init__(message)
        self.status_code = status_code


FAILED = "Something went wrong and this did not finish. Try again, and reload the page if it keeps happening."


def hook_failures() -> None:
    """An event that breaks tells the user so, in words that give nothing away; the details go to the log. Without this Gradio says nothing at all."""
    import gradio as gr  # not at the top: api/ uses APIError without the page

    original = gr.Blocks.call_function
    if getattr(original, "_reports", False):
        return

    @functools.wraps(original)
    async def call_function(self, block_fn, *args, **kwargs):
        try:
            return await original(self, block_fn, *args, **kwargs)
        except gr.Error:  # written for the user
            raise
        except APIError as e:  # so are these
            raise gr.Error(str(e), duration=None) from None
        except Exception:
            fn = self.fns[block_fn] if isinstance(block_fn, int) else block_fn
            logging.getLogger(__name__).exception("event %s failed", getattr(fn, "name", fn))
            raise gr.Error(FAILED, duration=None) from None

    call_function._reports = True
    gr.Blocks.call_function = call_function
