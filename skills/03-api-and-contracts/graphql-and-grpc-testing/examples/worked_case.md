# Partial data and RPC deadlines

Select order.id and order.note, where note is nullable. Simulate the note resolver failing. Expect the id to survive, note to be null and the error path to identify order.note. For the RPC fixture, return a known order within its deadline, then delay a second call past its deadline and expect DEADLINE_EXCEEDED.

Synapse Hub was created by **Thế Vị (@TeeVee98)** under the MIT License.
