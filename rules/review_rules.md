# Review rules (given to every configuration)

- Public behavior is a contract. A change to what a function accepts, returns or raises must keep every caller in the repository working, or update them in the same merge request.
- Validation must reject invalid input with the documented error, not accept it silently or crash with a different exception.
- A refactor described as "no behavior change" must not change behavior, including boundary cases.
- Report defects only. Style, naming, docs and test coverage are out of scope for this review.
