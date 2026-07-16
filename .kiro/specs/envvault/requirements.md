# Requirements Document

## Introduction

EnvVault is a self-hosted, lightweight environment and secret management system. It allows teams to organize configuration values and secrets by Project and Environment (e.g., dev, uat, staging, prod, or custom environments), store secret values encrypted at rest, and retrieve them programmatically from CI/CD pipelines or applications via a token-authenticated REST API. A web-based Admin UI provides project/environment/variable management, secret reveal-on-demand, API token management, and `.env`-format export. EnvVault ships as a Docker-deployable package backed by Turso by default, with an option to use PostgreSQL.

## Glossary

- **System**: The complete EnvVault application, comprising the Backend_API, Encryption_Service, Database, and Admin_UI.
- **Backend_API**: The REST API service (FastAPI or Flask) that serves both the External_API and the Admin_API.
- **External_API**: The subset of Backend_API endpoints used by CI/CD systems and applications to fetch decrypted Variable values, authorized via API_Token.
- **Admin_API**: The subset of Backend_API endpoints used to perform CRUD operations on Project, Environment, Variable, and API_Token resources, authorized via Admin_Session or Admin_Token.
- **Admin_UI**: The web-based user interface (Svelte or React) used by an Admin_User to manage Projects, Environments, Variables, and API_Tokens.
- **Admin_User**: An authenticated human user permitted to manage EnvVault resources through the Admin_UI or Admin_API.
- **CI_Client**: Any external caller (CI/CD pipeline, application, script) that authenticates with an API_Token to read Variables through the External_API.
- **Project**: A named container that groups one or more Environments.
- **Environment**: A named container within a Project that holds Variables. Standard Environment names include dev, uat, staging, and prod; Admin_User may also create custom Environment names.
- **Variable**: A key-value pair stored within an Environment. A Variable has a Key, a Value, and a Secret_Flag.
- **Secret_Variable**: A Variable whose Secret_Flag is set to true, indicating its Value must be encrypted at rest and hidden by default in the Admin_UI.
- **Plaintext_Value**: The unencrypted form of a Variable's Value.
- **Encrypted_Value**: The ciphertext form of a Secret_Variable's Value, produced by the Encryption_Service.
- **Encryption_Service**: The System component responsible for encrypting and decrypting Secret_Variable values using symmetric encryption (e.g., Fernet) and the Master_Key.
- **Master_Key**: A symmetric encryption key supplied to the Backend_API through a server-side environment variable, used by the Encryption_Service to encrypt and decrypt Secret_Variable values.
- **API_Token**: A credential issued by an Admin_User that grants a CI_Client read access to Variables through the External_API, scoped to a Project or to a specific Project-Environment pair.
- **Admin_Session**: An authenticated session established after an Admin_User successfully logs in with a username and password.
- **Admin_Credential**: The hashed password record used to authenticate an Admin_User.
- **Database**: The persistence layer storing Projects, Environments, Variables, API_Tokens, and Admin_Credentials. Turso is the default Database; PostgreSQL is a supported alternative selected through configuration.
- **Turso**: A SQLite-compatible (libSQL) embedded database engine used as the System's default Database. The System operates Turso as a local embedded database file by default, and may sync with a remote Turso Cloud database when a database URL and auth token are supplied through server-side configuration.
- **Audit_Log**: The System's record of administrative and access actions, which MUST NOT contain Plaintext_Value or Encrypted_Value content of any Secret_Variable.
- **Dotenv_Export**: A text representation of one or more Variables formatted as `KEY=VALUE` lines, one per line, suitable for use as a `.env` file.

## Requirements

### Requirement 1: Project Management

**User Story:** As an Admin_User, I want to create and delete Projects, so that I can organize configuration and secrets for each distinct application or service I manage.

#### Acceptance Criteria

1. WHEN an Admin_User submits a request to create a Project with a name that, after trimming leading and trailing whitespace, is between 1 and 100 characters in length and does not duplicate an existing Project's name under a case-insensitive comparison of trimmed names, THE Admin_API SHALL create the Project using the trimmed name and return its identifier.
2. IF an Admin_User submits a request to create a Project whose trimmed name matches an existing Project's trimmed name using a case-insensitive comparison, THEN THE Admin_API SHALL reject the request and return a descriptive error indicating the name is already in use.
3. IF an Admin_User submits a request to create a Project with a name that, after trimming leading and trailing whitespace, is empty or exceeds 100 characters, THEN THE Admin_API SHALL reject the request and return a descriptive validation error.
4. WHEN an Admin_User requests deletion of a Project, THE Admin_API SHALL delete the Project along with all of its Environments, Variables, and API_Tokens scoped to the Project or to any Environment within the Project.
5. WHEN an Admin_User requests the list of Projects, THE Admin_API SHALL return all Projects ordered by creation time ascending, along with the count of Environments contained in each.
6. IF an Admin_User requests an operation on a Project identifier that does not exist, THEN THE Admin_API SHALL return a not-found error.

### Requirement 2: Environment Management

**User Story:** As an Admin_User, I want to add and remove Environments within a Project, so that I can separate configuration between stages such as dev, uat, staging, and prod, or custom stages I define.

#### Acceptance Criteria

1. WHEN an Admin_User submits a request to create an Environment with a name that is 1 to 100 characters long and contains only letters, digits, hyphens, and underscores, within a Project, THE Admin_API SHALL create the Environment scoped to that Project.
2. IF an Admin_User submits a request to create an Environment with a name that is empty, exceeds 100 characters, or contains characters other than letters, digits, hyphens, and underscores, THEN THE Admin_API SHALL reject the request and return a descriptive validation error indicating the name is invalid, without creating the Environment.
3. IF an Admin_User submits a request to create an Environment whose name duplicates an existing Environment name within the same Project using a case-insensitive comparison, THEN THE Admin_API SHALL reject the request and return a descriptive error indicating the name is already in use within that Project.
4. THE Admin_API SHALL allow two different Projects to each contain an Environment with the same name without conflict, checking name uniqueness only within the Project being modified using a case-insensitive comparison.
5. WHERE an Admin_User provides a custom Environment name outside the standard set of dev, uat, staging, and prod, THE Admin_API SHALL accept the custom name subject to the same format and case-insensitive uniqueness validation as standard names.
6. WHEN an Admin_User requests deletion of an Environment, THE Admin_API SHALL delete the Environment along with all Variables it contains and SHALL invalidate all API_Tokens scoped to that Environment.
7. IF an Admin_User requests an operation on an Environment identifier that does not exist within the specified Project, THEN THE Admin_API SHALL return a not-found error.
8. WHEN an Admin_User requests the list of Environments within a Project, THE Admin_API SHALL return the name of each Environment scoped to that Project.

### Requirement 3: Variable Management

**User Story:** As an Admin_User, I want to create, view, edit, and delete key-value Variables within an Environment, so that I can maintain the configuration values and secrets an application needs.

#### Acceptance Criteria

1. WHEN an Admin_User submits a request to create a Variable with a non-empty Key of at most 255 characters and a Value of at most 65,536 characters within an Environment, THE Admin_API SHALL create the Variable scoped to that Environment, defaulting Secret_Flag to false when not submitted.
2. IF an Admin_User submits a request to create a Variable whose Key duplicates an existing Key within the same Environment using an exact, case-sensitive match, THEN THE Admin_API SHALL reject the request and return a descriptive error indicating the key is already in use within that Environment.
3. IF an Admin_User submits a request to create or update a Variable with an empty Key, a whitespace-only Key, a Key exceeding 255 characters, a Key containing characters outside letters, digits, and underscores, or a Value exceeding 65,536 characters, THEN THE Admin_API SHALL reject the request and return a descriptive validation error, applying this validation identically to both create and update requests.
4. IF an Admin_User submits a request to update an existing Variable with a Key different from its current Key, THEN THE Admin_API SHALL reject the request and return a descriptive error indicating that a Variable's Key cannot be changed after creation.
5. WHEN an Admin_User submits a request to update the Value or Secret_Flag of an existing Variable, THE Admin_API SHALL persist the updated Value or Secret_Flag.
6. WHEN an Admin_User submits a request to delete a Variable, THE Admin_API SHALL remove the Variable from its Environment.
7. WHEN an Admin_User requests the list of Variables for an Environment, THE Admin_API SHALL return each Variable's Key and Secret_Flag, and SHALL return the Plaintext_Value only for Variables whose Secret_Flag is false; THE Admin_API SHALL NOT include the Plaintext_Value or Encrypted_Value of any Secret_Variable in the list response.
8. WHEN an Admin_User explicitly requests reveal of a specific Secret_Variable, THE Admin_API SHALL decrypt and return its Plaintext_Value for that single request.
9. IF an Admin_User requests an operation on a Variable Key that does not exist within the specified Environment, THEN THE Admin_API SHALL return a not-found error.

### Requirement 4: Secret Encryption at Rest

**User Story:** As an Admin_User, I want Secret_Variable values encrypted before they are stored, so that raw secret values are never exposed if the Database is accessed directly.

#### Acceptance Criteria

1. WHEN a Variable is created or updated with Secret_Flag set to true, THE Encryption_Service SHALL encrypt the Plaintext_Value using the Master_Key before THE Database persists it, and THE Database SHALL store only the Encrypted_Value.
2. THE Database SHALL NOT persist a Plaintext_Value for any Variable whose Secret_Flag is true.
3. WHEN a CI_Client or Admin_User retrieves a Secret_Variable through an endpoint that returns decrypted content, THE Encryption_Service SHALL decrypt the Encrypted_Value using the Master_Key before THE Backend_API returns it.
4. THE System SHALL NOT write a Plaintext_Value of any Secret_Variable to the Audit_Log or to any application log output.
5. IF the Backend_API starts without a Master_Key configured in the server environment, THEN THE Backend_API SHALL start and SHALL report a configuration warning identifying the missing Master_Key.
6. WHILE the Backend_API is running without a Master_Key configured in the server environment, THE Backend_API SHALL reject any request requiring encryption or decryption of a Secret_Variable with a descriptive configuration error.
7. IF the Encryption_Service fails to decrypt a Secret_Variable's Encrypted_Value using the configured Master_Key, THEN THE Backend_API SHALL return an error indicating the value cannot be decrypted, without exposing the Encrypted_Value or internal exception detail.
8. WHEN a Variable's Secret_Flag is changed from true to false, THE Backend_API SHALL decrypt the existing Encrypted_Value and store it as a Plaintext_Value.
9. WHEN a Variable's Secret_Flag is changed from false to true, THE Encryption_Service SHALL encrypt the existing Plaintext_Value and THE Database SHALL replace it with the resulting Encrypted_Value.

### Requirement 5: External API for CI/CD Variable Retrieval

**User Story:** As a CI_Client, I want to fetch decrypted Variables for a specific Project and Environment using an API_Token, so that I can inject configuration and secrets into a pipeline or application at runtime.

#### Acceptance Criteria

1. WHEN a CI_Client sends a request to the External_API with a valid, unrevoked API_Token authorized for the requested Project and Environment, THE External_API SHALL return, for each Variable in that Environment, its Key, its Value (decrypted to Plaintext_Value for Secret_Variable entries), and its Secret_Flag; WHERE the requested Environment contains no Variables, THE External_API SHALL return an empty collection of Variables rather than an error.
2. IF a CI_Client sends a request to any External_API endpoint without presenting an API_Token, or presents an API_Token value that does not conform to the fixed format in which the Admin_API generates API_Token values (Requirement 7.1), THEN THE External_API SHALL reject the request with an unauthorized error; THE External_API SHALL apply this same format validation identically to every External_API endpoint.
3. IF a CI_Client sends a request to the External_API with a well-formed, unrevoked API_Token that does not authorize access to the requested Project or Environment, or that references a Project or Environment identifier that does not exist, THEN THE External_API SHALL reject the request with a forbidden error, and THE External_API SHALL respond identically in either case such that the response does not reveal whether the requested Project or Environment exists.
4. IF a CI_Client sends a request to the External_API with an API_Token that has been revoked, THEN THE External_API SHALL reject the request with an unauthorized error.
5. WHEN a CI_Client requests a single Variable by Key from the External_API using an authorized API_Token, THE External_API SHALL perform an exact, case-sensitive match of the requested Key against Variable Keys in the requested Environment and SHALL return that Variable's decrypted Value.
6. IF a CI_Client requests a single Variable by Key that does not exist within the requested Environment, THEN THE External_API SHALL return a not-found error.
7. WHEN a CI_Client requests variables in Dotenv_Export format from the External_API using an authorized API_Token, THE External_API SHALL return all Variables of the requested Environment formatted as `KEY=VALUE` lines with Secret_Variable values decrypted.
8. THE External_API SHALL NOT return Variables belonging to a Project or Environment for which the presented API_Token is not authorized.
9. IF a request to the External_API meets more than one rejection condition simultaneously among a missing or malformed API_Token, a revoked API_Token, and an API_Token lacking authorization for the requested Project or Environment, THEN THE External_API SHALL evaluate the conditions in the following precedence order: first missing or malformed API_Token (Criterion 2), second revoked API_Token (Criterion 4), third unauthorized scope or nonexistent Project or Environment (Criterion 3), and SHALL return only the error corresponding to the highest-precedence condition that applies.

### Requirement 6: Admin Management API Authentication

**User Story:** As an Admin_User, I want the Admin_API protected by authentication separate from CI/CD tokens, so that only authorized administrators can manage Projects, Environments, Variables, and API_Tokens.

#### Acceptance Criteria

1. WHEN an Admin_User submits login credentials that match an existing Admin_Credential, THE Admin_API SHALL establish an Admin_Session and return a session credential to the Admin_UI for use in authenticating subsequent Admin_API requests.
2. IF an Admin_User submits a login request with a missing, malformed, or incorrect username or password, THEN THE Admin_API SHALL reject the login request with a single authentication error message that does not state which of the username or the password was incorrect and does not indicate whether the submitted username exists; the Admin_UI MAY still apply field-specific visual indication (such as highlighting) to the login form fields.
3. THE Database SHALL store the Admin_Credential as a salted hash and SHALL NOT store the Admin_User's plaintext password.
4. IF a request to any Admin_API endpoint is made without a valid Admin_Session or a valid Admin_Token, THEN THE Admin_API SHALL reject the request with an unauthorized error; an Admin_Session or Admin_Token SHALL be considered valid only if it has not been invalidated by logout, has not expired, and has not been revoked; presenting either a valid Admin_Session or a valid Admin_Token SHALL be sufficient to authorize any Admin_API operation.
5. WHEN an Admin_User logs out, THE Admin_API SHALL invalidate the corresponding Admin_Session.
6. WHILE an Admin_Session has exceeded its configured expiration duration, THE Admin_API SHALL treat the session as invalid and SHALL require re-authentication for further Admin_API requests; WHERE no expiration duration is configured, THE Admin_API SHALL apply a default expiration of 24 hours since the Admin_Session's last authentication.

### Requirement 7: API Token Management

**User Story:** As an Admin_User, I want to create, view, copy, and revoke API_Tokens with granular access scope, so that I can control exactly which CI/CD systems can read which Project or Environment data.

#### Acceptance Criteria

1. WHEN an Admin_User creates an API_Token scoped to a Project, THE Admin_API SHALL generate a unique token value and authorize it for read access to all Environments within that Project.
2. WHERE an Admin_User scopes an API_Token to a specific Environment within a Project, THE Admin_API SHALL restrict that API_Token's read access to only that Project-Environment pair.
3. IF an Admin_User submits a request to create an API_Token that does not specify a Project scope, THEN THE Admin_API SHALL reject the request and return a descriptive validation error.
4. IF an Admin_User submits a request to create an API_Token scoped to a Project or a Project-Environment pair that does not exist, THEN THE Admin_API SHALL reject the request and return a not-found error.
5. WHEN an Admin_User creates an API_Token, THE Admin_API SHALL make the full token value available to the Admin_User exactly once, for a single one-time display session that ends when the Admin_User explicitly confirms it has been copied or closes the display.
6. THE Admin_API SHALL NOT return a previously created API_Token's full value in any subsequent list or retrieval request once its one-time display session has ended.
7. WHEN an Admin_User requests the list of API_Tokens for a Project, THE Admin_API SHALL return every API_Token scoped to that Project or to any Environment within that Project, including each token's identifier, scope, creation date, and revocation status, without its full token value.
8. WHEN an Admin_User revokes an API_Token, THE Admin_API SHALL mark the API_Token as revoked such that subsequent External_API requests using that token are rejected.
9. IF an Admin_User attempts to revoke an API_Token that does not exist or was already revoked, THEN THE Admin_API SHALL return a descriptive error.

### Requirement 8: Admin UI - Project and Environment Management

**User Story:** As an Admin_User, I want a web interface to create and delete Projects and Environments, so that I can manage my configuration structure without calling the API directly.

#### Acceptance Criteria

1. WHEN the Admin_API confirms successful creation of a Project, THE Admin_UI SHALL display the newly created Project in the Project list without requiring a manual page reload.
2. IF the Admin_API rejects a create-Project or create-Environment request due to a validation error (including but not limited to a duplicate name), THEN THE Admin_UI SHALL display the returned error message next to the corresponding form field.
3. WHEN an Admin_User requests deletion of a Project or Environment through the Admin_UI, THE Admin_UI SHALL prompt for confirmation before submitting the deletion request to the Admin_API.
4. WHEN the Admin_API confirms successful deletion of a Project or Environment, THE Admin_UI SHALL remove it from the displayed list.
5. IF a deletion request for a Project or Environment is submitted to the Admin_API without an accompanying confirmation parameter, THEN THE Admin_API SHALL reject the request with a descriptive error requiring explicit confirmation, regardless of whether the Admin_UI displayed a confirmation prompt.
6. WHEN an Admin_User selects a Project, THE Admin_UI SHALL display the list of Environments within that Project, or an empty-state message indicating no Environments exist if the Project has none.
7. IF the Admin_API rejects a deletion request for a Project or Environment, THEN THE Admin_UI SHALL display the returned error message and SHALL retain the item in the displayed list.
8. WHEN the Admin_API confirms successful creation of an Environment, THE Admin_UI SHALL display the newly created Environment in the Environment list without requiring a manual page reload.
9. IF the Admin_UI fails to load the list of Environments for a selected Project, THEN THE Admin_UI SHALL display an error message indicating the load failure.

### Requirement 9: Admin UI - Variable Management with Secret Reveal

**User Story:** As an Admin_User, I want to view, add, edit, and delete Variables in the Admin_UI, with secret values hidden by default and revealed only on demand, so that sensitive values are not exposed on screen by default.

#### Acceptance Criteria

1. WHEN an Admin_User views the Variable list for an Environment, THE Admin_UI SHALL display each Variable's Key, SHALL display the Value unmasked for any Variable whose Secret_Flag is false, and SHALL mask the Value of any Variable whose Secret_Flag is true.
2. WHEN an Admin_User clicks the reveal control for a Secret_Variable, THE Admin_UI SHALL request the decrypted Plaintext_Value from the Admin_API and display it.
3. IF the Admin_API request to reveal a Secret_Variable's Plaintext_Value fails, THEN THE Admin_UI SHALL display an error message and SHALL keep the Variable's Value masked.
4. WHEN an Admin_User navigates away from a revealed Secret_Variable by reloading the Variable list, navigating to a different page, or switching to a different Environment or Project, THE Admin_UI SHALL re-mask the Value by default.
5. WHEN an Admin_User submits the add-Variable form with a Key, Value, and Secret_Flag, THE Admin_UI SHALL send the create request to the Admin_API and display the resulting Variable in the list, masked according to its Secret_Flag.
6. IF the Admin_API rejects an add-Variable or edit-Variable request for any reason, including validation errors, THEN THE Admin_UI SHALL display the returned error message next to the corresponding form field where applicable and SHALL retain the Admin_User's entered form values.
7. WHEN an Admin_User edits a Variable's Value or toggles its Secret_Flag and the Admin_API confirms the update, THE Admin_UI SHALL reflect the confirmed Value and Secret_Flag in the displayed list, masking the Value according to the confirmed Secret_Flag.
8. WHEN an Admin_User requests deletion of a Variable, THE Admin_UI SHALL prompt for confirmation before submitting the deletion request to the Admin_API.
9. WHEN the Admin_API confirms successful deletion of a Variable, THE Admin_UI SHALL remove it from the displayed list.
10. IF the Admin_API rejects a Variable deletion request, THEN THE Admin_UI SHALL display the returned error message and SHALL retain the Variable in the displayed list.

### Requirement 10: Admin UI - Copy as .env

**User Story:** As an Admin_User, I want to copy a single Variable's value or an entire Environment as .env formatted text, so that I can quickly paste configuration into local development tools.

#### Acceptance Criteria

1. WHEN an Admin_User clicks the copy control on a single Variable, THE Admin_UI SHALL retrieve that Variable's current decrypted Value from the Admin_API, regardless of whether the Value is currently displayed masked or revealed, and copy the retrieved decrypted Value to the system clipboard.
2. WHEN an Admin_User clicks the copy-as-.env control for an Environment, THE Admin_UI SHALL retrieve the Dotenv_Export for that Environment with Secret_Variable values decrypted from the Admin_API and, upon successful retrieval, copy it to the system clipboard, where an Environment containing zero Variables SHALL result in an empty string being copied.
3. WHEN a copy action completes successfully, THE Admin_UI SHALL display a confirmation indicating the content was copied, remaining visible for at least 2 seconds and auto-dismissed within 5 seconds.
4. IF a copy action fails because clipboard access is unavailable, access is denied, or the clipboard write otherwise fails, THEN THE Admin_UI SHALL display an error message and SHALL NOT display the decrypted content as a fallback without explicit Admin_User action.
5. IF a copy action fails because the Admin_API retrieval of the decrypted Value or Dotenv_Export is unsuccessful, THEN THE Admin_UI SHALL display an error message indicating the retrieval failure, SHALL NOT write any content to the system clipboard, and SHALL preserve the prior masked or revealed display state of the affected Variable or Environment.

### Requirement 11: Admin UI - API Token Management

**User Story:** As an Admin_User, I want to create, copy, and revoke API_Tokens from the Admin_UI, so that I can manage CI/CD access without using the API directly.

#### Acceptance Criteria

1. WHEN an Admin_User submits the create-API_Token form with a selected Project and optional Environment scope, THE Admin_UI SHALL display the newly generated token value in a one-time, copyable display that remains visible until the Admin_User explicitly dismisses it or confirms it has been copied.
2. WHILE the one-time token display is visible, THE Admin_UI SHALL allow the Admin_User to click the copy control to copy the full token value to the system clipboard.
3. WHEN an Admin_User dismisses or confirms the one-time token display, THE Admin_UI SHALL disable further copying of that token's full value and SHALL NOT redisplay it.
4. IF the Admin_UI fails to render the one-time token display after the Admin_API successfully creates an API_Token, THEN THE Admin_UI SHALL retain the created API_Token and SHALL display a retry control that re-attempts rendering the one-time token display, rather than deleting the token.
5. WHEN an Admin_User views the API_Token list, THE Admin_UI SHALL display each token's scope, creation date, and revocation status without displaying its full value.
6. WHEN an Admin_User requests revocation of an API_Token, THE Admin_UI SHALL prompt for confirmation before submitting the revocation request to the Admin_API.
7. WHEN an API_Token revocation is confirmed by the Admin_API, THE Admin_UI SHALL update the token's displayed status to revoked.
8. IF the Admin_API rejects a create-API_Token request due to a missing or invalid Project or Environment, THEN THE Admin_UI SHALL display a field-level error message identifying the invalid field and SHALL NOT display a one-time token display.
9. IF the Admin_API returns an error in response to an API_Token revocation request, THEN THE Admin_UI SHALL display an error message, SHALL preserve the token's prior displayed status, and SHALL NOT update the token's displayed status to revoked.
10. IF a copy action fails while the one-time token display is visible, THEN THE Admin_UI SHALL display an error message, SHALL keep the one-time token display visible, and SHALL offer the Admin_User a retry control or a means to manually select the token value for copying.

### Requirement 12: Database Configuration

**User Story:** As an operator deploying EnvVault, I want Turso to work out of the box and PostgreSQL to be usable through configuration, so that I can start quickly and scale up storage later without code changes.

#### Acceptance Criteria

1. WHERE no external Database connection is configured, THE Backend_API SHALL use a local embedded Turso database file as the Database.
2. WHERE a PostgreSQL connection is provided through configuration, THE Backend_API SHALL use PostgreSQL as the Database instead of Turso, taking precedence over any Turso Cloud configuration if both are provided.
3. THE Backend_API SHALL use the same data schema and API behavior regardless of whether Turso or PostgreSQL is the configured Database, meaning identical tables, columns, and constraints, and identical response content for equivalent requests.
4. IF the configured PostgreSQL connection cannot be established at startup, THEN THE Backend_API SHALL fall back to using the local embedded Turso database and SHALL log a descriptive warning identifying the connection failure and the fallback.
5. WHERE a remote Turso Cloud database URL and auth token are both provided through configuration and no PostgreSQL connection is configured, THE Backend_API SHALL sync with the remote Turso Cloud database instead of using a purely local embedded Turso database file.
6. IF only a Turso Cloud database URL or only a Turso Cloud auth token is provided through configuration, but not both, THEN THE Backend_API SHALL fall back to using the local embedded Turso database and SHALL log a descriptive warning identifying the incomplete configuration.
7. IF the configured Turso Cloud sync cannot be established at startup, THEN THE Backend_API SHALL fall back to using the local embedded Turso database and SHALL log a descriptive warning identifying the sync failure and the fallback.

### Requirement 13: Deployment Packaging

**User Story:** As an operator, I want EnvVault packaged as a Docker image with a docker-compose configuration, so that I can deploy it on any VPS or local machine with minimal setup.

#### Acceptance Criteria

1. THE System SHALL provide a Dockerfile that builds a container image containing the Backend_API and the built Admin_UI assets. WHEN a container is started from that image, THE Backend_API SHALL start as a running process within the container and SHALL begin serving HTTP requests on its configured port within 30 seconds of container start.
2. THE System SHALL provide a docker-compose.yml that starts the System with a default local embedded Turso-backed configuration using a single `docker compose up` invocation, without requiring any additional build step or manual configuration.
3. WHERE an operator supplies PostgreSQL connection configuration through environment variables to the docker-compose configuration, THE System SHALL connect to that PostgreSQL instance instead of using the local embedded Turso database, subject to the fallback behavior described in Requirement 12.
4. THE System SHALL provide documentation enumerating the environment variables required to run the container, specifying that the Master_Key is required whenever any operation involves encryption or decryption of a Secret_Variable, that the PostgreSQL and Turso Cloud connection variables described in Requirement 12 are optional, and describing the steps to run the container on a VPS or local machine.
5. WHEN the container starts with the Master_Key present in the server environment, THE Backend_API SHALL become ready to serve requests using the default local embedded Turso database without requiring any other environment variable to be set.
6. THE System SHALL provide a docker-compose configuration that maps the Backend_API's HTTP listening port to a documented host port.
7. THE System SHALL provide a docker-compose configuration that mounts a host-persistent volume to the file location used by the local embedded Turso database.
8. WHEN the System's container is stopped and subsequently restarted using the docker-compose configuration, THE Backend_API SHALL retain all Secret_Variable and Database data that existed prior to the stop, with no data loss.

### Requirement 14: Security Hardening and Logging

**User Story:** As an operator, I want EnvVault to follow secure-by-default practices, so that deploying it does not introduce avoidable security risks.

#### Acceptance Criteria

1. THE System SHALL NOT write any Plaintext_Value or Encrypted_Value of a Secret_Variable to log output or to the Audit_Log at any log level.
2. THE System SHALL NOT write any API_Token full value or Admin_Credential to log output or to the Audit_Log at any log level.
3. THE System documentation SHALL instruct operators to run the Backend_API behind HTTPS in production and SHALL describe at least one concrete method for configuring a reverse proxy or TLS termination for that purpose.
4. WHEN an unauthorized or forbidden request is received by the External_API or Admin_API, THE System SHALL record the access attempt in the Audit_Log with the requested resource identified by its Project, Environment, or Variable identifier, the timestamp, and a rejection reason categorized as either "unauthorized" (missing or invalid authentication) or "forbidden" (authenticated but insufficient permission), without recording any secret content.
5. IF a request to the Backend_API omits required authentication, or is authenticated but unauthorized, and also targets a nonexistent resource, THEN THE Backend_API SHALL return the authentication or authorization error respectively and SHALL NOT reveal whether the resource exists.
6. WHEN an administrative action to create, update, delete, or reveal a resource via the Admin_API completes successfully, THE System SHALL record the action in the Audit_Log with the acting identity, the affected resource identified by its Project, Environment, or Variable identifier, the action type, and the timestamp, without recording any secret content.

### Requirement 15: Master Key Handling

**User Story:** As an operator, I want clear behavior and guidance around the Master_Key, so that I can operate EnvVault safely and understand the implications of rotating it.

#### Acceptance Criteria

1. THE Backend_API SHALL read the Master_Key exclusively from a server-side environment variable and SHALL NOT accept a Master_Key value through the Admin_API, Admin_UI, or any other interface.
2. IF the Master_Key is absent at startup, THEN THE Backend_API SHALL permit startup and non-secret operations to proceed, consistent with Requirement 4.5, and SHALL reject only operations that require encryption or decryption of a Secret_Variable at the point they are requested, returning an error message indicating the Master_Key is not configured.
3. IF the Master_Key environment variable is present at startup but does not conform to the format required by the Backend_API (e.g., incorrect length or encoding), THEN THE Backend_API SHALL fail to start, SHALL NOT proceed to accept requests, and SHALL return an error message indicating the Master_Key is invalid.
4. IF the Master_Key used to start the Backend_API differs from the Master_Key used to encrypt existing Secret_Variable values, THEN THE Backend_API SHALL fail to decrypt those values and SHALL return the decryption error described in Requirement 4 rather than returning corrupted or partial data.
5. THE Backend_API SHALL NOT log, display, or return the Master_Key value through any interface, including the Admin_API, Admin_UI, error messages, or system logs.
6. THE System documentation SHALL describe a procedure for rotating the Master_Key that includes decrypting all Secret_Variable values with the old Master_Key, re-encrypting them with the new Master_Key, verifying that the re-encrypted values can be successfully decrypted with the new Master_Key, and retaining the old Master_Key until this verification succeeds, discarding the old Master_Key only after successful verification.

### Requirement 16: Performance and Footprint

**User Story:** As an operator running EnvVault on a small VPS, I want the System to start quickly and use minimal resources, so that it can run alongside other services without significant overhead.

#### Acceptance Criteria

1. WHEN the Backend_API container starts with the default local embedded Turso Database, THE Backend_API SHALL become ready to accept requests within 5 seconds, measured from container start to the first successful response to a basic request or health check, when run on a host allocating at least 1 CPU core and 512 MB RAM to the container with no other process contending for that CPU or RAM.
2. WHEN a CI_Client or Admin_User requests up to 200 Variables for a single Environment in a single request, THE Backend_API SHALL return the response within 500 milliseconds, measured from receipt of the request by the Backend_API to the start of the response transmission, excluding network latency outside the System, under the same CPU and RAM allocation and no-contention condition defined in Criterion 1.
3. THE Admin_UI production build SHALL have an initial JavaScript bundle size of at most 500 KB before compression, where the initial JavaScript bundle consists of the JavaScript files loaded on first page load and excludes any lazy-loaded or code-split chunks retrieved only on subsequent navigation or user action.
4. WHILE the Backend_API is running with the default local embedded Turso Database and is not actively processing a request, THE Backend_API process SHALL consume no more than 256 MB of RAM.
